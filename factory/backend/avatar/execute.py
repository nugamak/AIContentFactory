"""Isolated CUDA subprocess. Inputs and executable are verified by the Factory worker."""
from __future__ import annotations

import argparse
import ctypes
import csv
import json
import math
import os
import re
from pathlib import Path
import signal
import subprocess
import sys
import threading
import time
import wave

sys.path.insert(0, str(Path(__file__).parent))
os.environ["OPENBLAS_NUM_THREADS"] = "2"
os.environ["OMP_NUM_THREADS"] = "2"

import numpy as np
import onnxruntime as ort
import psutil
from scipy.optimize import nnls
from scipy.signal import resample_poly

from audio import pcm
from rig import Scene, animated_face, static_scene

RATE = 16000
FPS = 30
WINDOW = 8320
HEAVY = {"Conv", "FusedConv", "MatMul", "FusedMatMul", "Gemm", "Attention", "MultiHeadAttention"}
CHANNELS = (
    "browInnerUp", "browOuterUpLeft", "browOuterUpRight", "browDownLeft", "browDownRight",
    "cheekSquintLeft", "cheekSquintRight", "eyeBlinkLeft", "eyeBlinkRight", "eyeWideLeft", "eyeWideRight",
    "jawOpen", "jawForward", "mouthClose", "mouthFunnel", "mouthPucker", "mouthPressLeft", "mouthPressRight",
    "mouthSmileLeft", "mouthSmileRight", "mouthStretchLeft", "mouthStretchRight", "mouthLowerDownLeft",
    "mouthLowerDownRight", "mouthUpperUpLeft", "mouthUpperUpRight", "mouthFrownLeft", "mouthFrownRight",
)


class Monitor:
    def __init__(self, *, observe_gpu=True):
        self.proc = psutil.Process()
        self.stop = threading.Event()
        self.state = {"rss_peak_bytes": 0, "gpu_device_peak_bytes": None, "gpu_process_peak_bytes": None,
                      "gpu_utilization_peak": None, "gpu_device_initial_bytes": None}
        try:
            import pynvml
        except ImportError:
            self.nvml = None
        else:
            self.nvml = None
            try:
                if observe_gpu:
                    pynvml.nvmlInit()
                    self.device = pynvml.nvmlDeviceGetHandleByIndex(0)
                    self.state["gpu_device_initial_bytes"] = pynvml.nvmlDeviceGetMemoryInfo(self.device).used
                    self.nvml = pynvml
            except pynvml.NVMLError:
                pass
        self.thread = threading.Thread(target=self.sample, daemon=True)

    def peak(self, key, value):
        self.state[key] = max(self.state[key] or 0, value)

    def sample(self):
        while True:
            procs = [self.proc, *self.proc.children(recursive=True)]
            rss = 0
            for proc in procs:
                try:
                    rss += proc.memory_info().rss
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    continue
            self.peak("rss_peak_bytes", rss)
            if self.nvml is not None:
                try:
                    memory = self.nvml.nvmlDeviceGetMemoryInfo(self.device)
                    self.peak("gpu_device_peak_bytes", memory.used)
                    self.peak("gpu_utilization_peak", self.nvml.nvmlDeviceGetUtilizationRates(self.device).gpu)
                    for proc in self.nvml.nvmlDeviceGetComputeRunningProcesses(self.device):
                        amount = proc.usedGpuMemory
                        if proc.pid == self.proc.pid and isinstance(amount, int) and 0 <= amount <= memory.total:
                            self.peak("gpu_process_peak_bytes", amount)
                except self.nvml.NVMLError:
                    pass
            if self.stop.wait(.07):
                break

    def __enter__(self):
        self.started = self.proc.cpu_times()
        self.thread.start()
        return self

    def __exit__(self, *_):
        self.stop.set()
        self.thread.join()
        ended = self.proc.cpu_times()
        self.state["cpu_seconds"] = ended.user + ended.system - self.started.user - self.started.system
        if self.nvml is not None:
            self.nvml.nvmlShutdown()


def prepare_audio(arguments):
    source, rate, channels = pcm(arguments.input.read_bytes(), arguments.seconds)
    samples = np.frombuffer(source, dtype="<i2").astype("float32").reshape((-1, channels)).mean(axis=1)/32768
    if rate != RATE:
        divisor = math.gcd(rate, RATE)
        samples = resample_poly(samples, RATE//divisor, rate//divisor)
    samples = np.pad(samples, (0,max(0, RATE*arguments.seconds-len(samples))))[:RATE*arguments.seconds]
    samples = np.clip(samples,-1,.99996)
    if np.max(np.abs(samples)) < .015:
        raise ValueError("AVATAR_AUDIO_SILENT")
    with wave.open("audio.wav", "wb") as track:
        track.setparams((1,2,RATE,0,"NONE","not compressed"))
        track.writeframes((samples*32768).astype("<i2").tobytes())
    return samples


def inference(arguments, samples, *, cpu_only=False):
    started = time.monotonic()
    if not cpu_only:
        ort.preload_dlls()
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    options.inter_op_num_threads = 1
    options.enable_profiling = True
    options.profile_file_prefix = "avatar-provider"
    providers = ["CPUExecutionProvider"] if cpu_only else ["CUDAExecutionProvider", "CPUExecutionProvider"]
    session = ort.InferenceSession(str(arguments.model/"network.onnx"), sess_options=options, providers=providers)
    session.disable_fallback()
    if session.get_providers()[0] != providers[0]:
        if cpu_only:
            raise RuntimeError("AVATAR_CPU_UNAVAILABLE")
        raise RuntimeError("AVATAR_CUDA_UNAVAILABLE")
    neutral_emotion = np.zeros((1,1,26),dtype="float32")

    def frame(audio):
        value = session.run(["result"], {"input":audio,"emotion":neutral_emotion})[0]
        if value.shape != (1,1,301) or not np.isfinite(value).all():
            raise ValueError("AVATAR_MODEL_OUTPUT_INVALID")
        return value[0,0]

    neutral = frame(np.zeros((1,1,WINDOW),dtype="float32"))
    path = Path(session.end_profiling())
    trace = json.loads(path.read_text(encoding="utf-8"))
    kernels = {(entry.get("args",{}).get("op_name"),entry.get("args",{}).get("provider")) for entry in trace}
    heavy = {provider for operator,provider in kernels if operator in HEAVY}
    if heavy != {providers[0]}:
        if cpu_only:
            raise RuntimeError("AVATAR_CPU_PARTITION_CHANGED")
        raise RuntimeError("AVATAR_CUDA_PARTITION_CHANGED")
    prepared = time.monotonic()
    rate = FPS if arguments.profile=="standard" else FPS//2
    times = np.arange(rate*arguments.seconds)/rate
    centres = np.rint(times * RATE).astype(int)
    padded = np.pad(samples.astype("float32") * np.float32(.85/np.max(np.abs(samples))), (WINDOW//2,WINDOW//2))
    frames = np.stack([frame(padded[index:index+WINDOW].reshape(1,1,WINDOW)) for index in centres])
    if np.linalg.norm(frames[:,:272]-neutral[None,:272],axis=1).max() < .001:
        raise ValueError("AVATAR_NO_MOTION")
    ended = time.monotonic()
    return times, frames[:,:272]-neutral[None,:272], {
        "preparation_s":prepared-started,"inference_s":ended-prepared,"neural_frames":len(frames),
        "neural_fps":rate,"inference_observed_fps":len(frames)/(ended-prepared),
        "execution_provider":providers[0],"cuda_heavy":heavy=={"CUDAExecutionProvider"},
        "cpu_auxiliary":any(provider=="CPUExecutionProvider" and op not in HEAVY for op,provider in kernels),
    }


def retarget(arguments,times,frames):
    with np.load(arguments.model/"model_data.npz",allow_pickle=False) as data:
        pca = data["shapes_matrix_skin"].reshape((272,184560))
    with np.load(arguments.model/"bs_skin.npz",allow_pickle=False) as data:
        shapes = np.stack([data[name].reshape(-1) for name in CHANNELS],axis=1)
    if not np.isfinite(pca).all() or not np.isfinite(shapes).all():
        raise ValueError("AVATAR_BASIS_INVALID")
    lower = np.linalg.cholesky((shapes.T @ shapes).astype("float64")+np.eye(len(CHANNELS))*.5)
    rhs = np.linalg.solve(lower, (frames @ (pca @ shapes)).T).T
    weights = np.clip(np.stack([nnls(lower.T, row)[0] for row in rhs]),0,1)
    if arguments.expression=="subtle":
        weights *= .72
    target = np.arange(FPS*arguments.seconds)/FPS
    return np.stack([np.interp(target,times,column) for column in weights.T],axis=1)


def render(arguments,weights):
    width,height=(540,960) if arguments.profile=="standard" else (360,640)
    scene=Scene(width,height)
    static_scene(scene)
    base,z=scene.rgb.copy(),scene.z.copy()
    command=[str(arguments.ffmpeg),"-nostdin","-v","error","-protocol_whitelist","file,pipe","-f","rawvideo","-pix_fmt","rgb24",
             "-s",f"{width}x{height}","-r","30","-i","pipe:0","-protocol_whitelist","file,pipe","-i","audio.wav",
             "-map","0:v:0","-map","1:a:0","-t",str(arguments.seconds),"-c:v","libx264","-threads","4",
             "-preset","fast","-crf","17" if arguments.profile=="standard" else "21","-pix_fmt","yuv420p",
             "-color_primaries","bt709","-colorspace","bt709","-color_trc","bt709","-color_range","tv",
             "-c:a","aac","-b:a","128k","-ar","48000","-movflags","+faststart",
             "-metadata","comment=Factory Avatar recipe " + arguments.recipe_sha256,"avatar.mp4"]
    with subprocess.Popen(command,stdin=subprocess.PIPE) as encoder:
        assert encoder.stdin is not None
        for row in weights:
            np.copyto(scene.rgb,base)
            np.copyto(scene.z,z)
            animated_face(scene,dict(zip(CHANNELS,row,strict=True)))
            encoder.stdin.write(scene.rgb.tobytes())
        encoder.stdin.close()
        if encoder.wait(timeout=45):
            raise RuntimeError("AVATAR_ENCODER_FAILED")


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--model",required=True,type=Path)
    parser.add_argument("--input",required=True,type=Path)
    parser.add_argument("--ffmpeg",required=True,type=Path)
    parser.add_argument("--seconds",required=True,choices=(5,15),type=int)
    parser.add_argument("--profile",required=True,choices=("standard","economy"))
    parser.add_argument("--expression",required=True,choices=("natural","subtle"))
    parser.add_argument("--recipe-sha256",required=True)
    args=parser.parse_args()
    if not re.fullmatch(r"[a-f0-9]{64}", args.recipe_sha256):
        parser.error("Expected a SHA-256 recipe identity")
    with Monitor() as monitor:
        start=time.monotonic()
        samples=prepare_audio(args)
        times,frames,record=inference(args,samples)
        rendered=time.monotonic()
        weights=retarget(args,times,frames)
        render_at=time.monotonic()
        render(args,weights)
        total=time.monotonic()
    print(json.dumps({**record,**monitor.state,"retarget_s":render_at-rendered,
                      "render_s":total-render_at,"wall_s":total-start,"output_frames":FPS*args.seconds,
                      "jaw_peak":float(weights[:,CHANNELS.index("jawOpen")].max())}))


if __name__=="__main__":
    if sys.platform=="linux":
        parent=os.getppid()
        result=ctypes.CDLL(None,use_errno=True).prctl(1,signal.SIGKILL,0,0,0)
        if result or os.getppid()!=parent or parent==1:
            raise SystemExit("AVATAR_PROCESS_GUARD_FAILED")
    main()
