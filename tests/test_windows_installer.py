"""Exercise native installer layout and extraction in a private temporary directory."""
import hashlib
import os
from pathlib import Path
import subprocess

import pytest


_LAYOUT = r"""
using System;
using System.Drawing;
using System.Linq;
using System.Windows.Forms;

static class LayoutTest {
    [STAThread]
    static int Main() {
        Application.EnableVisualStyles();
        foreach (float scale in new[] { 1f, 1.25f, 1.5f, 1.75f, 2f }) {
            using (var form = Setup.CreateForm())
            using (var font = new Font(form.Font.FontFamily, form.Font.Size * scale)) {
                form.Scale(new SizeF(scale, scale));
                form.Font = font;
                form.PerformLayout();

                var gpu = form.Controls.OfType<CheckBox>().Single(c => c.Text.Contains("GPU"));
                var muse = form.Controls.OfType<CheckBox>().Single(c => c.Text.Contains("Muse Video"));
                if (muse.Checked) return 2;
                if (muse.Bottom > form.Controls.OfType<Button>().Min(c => c.Top) ||
                    muse.Width < muse.PreferredSize.Width || muse.Height < muse.PreferredSize.Height) return 3;
                gpu.Checked = true;
                muse.Checked = true;
                if (form.Controls.OfType<CheckBox>().Any(c => c != muse && (c.Checked || c.Enabled))) return 4;
                muse.Checked = false;
                if (!gpu.Enabled) return 5;
                var note = form.Controls.OfType<Label>().OrderBy(c => c.Top).First();
                if (note.Bottom > gpu.Top || note.Height < note.PreferredHeight ||
                    !form.ClientRectangle.Contains(gpu.Bounds) ||
                    form.Controls.OfType<TextBox>().Any(c => c.Bounds.IntersectsWith(gpu.Bounds)) ||
                    gpu.Width < gpu.PreferredSize.Width || gpu.Height < gpu.PreferredSize.Height) {
                    Console.Error.WriteLine("Clipped at {0:P0}: note {1}, GPU {2}, needs {3}",
                        scale, note.Bounds, gpu.Bounds, gpu.PreferredSize);
                    return 1;
                }
            }
        }
        return 0;
    }
}
"""


def _compile(tmp_path, probe_code, main, cycle=""):
    root = Path(__file__).resolve().parents[1]
    code = (root / "tools/windows_beta/Setup.cs").read_text(encoding="utf-8")
    setup = tmp_path / "Setup.cs"
    code = code.replace("@PAYLOAD@", "0" * 64).replace("@CYCLE@", cycle)
    setup.write_text(code.replace("@DISCOVERY@", "true" if cycle else "false"), encoding="utf-8-sig")
    probe = tmp_path / (main + ".cs")
    probe.write_text(probe_code, encoding="utf-8-sig")
    compiler = Path(os.environ["SystemRoot"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    exe = tmp_path / (main + ".exe")
    subprocess.run(
        [compiler, "/nologo", "/main:" + main, "/platform:x64",
         "/r:System.IO.Compression.dll", "/r:Microsoft.CSharp.dll", "/r:System.Drawing.dll",
         "/out:" + str(exe), setup, probe],
        check=True, timeout=45,
    )
    return exe


@pytest.mark.skipif(os.name != "nt", reason="Windows Forms installer")
@pytest.mark.parametrize("cycle", ["", "a" * 64], ids=["standard", "local-cycle"])
def test_installer_gpu_label(tmp_path, cycle):
    subprocess.run([_compile(tmp_path, _LAYOUT, "LayoutTest", cycle)], check=True, timeout=15)


_EXTRACT = r"""
using System;
using System.IO;

class ExtractionTest : MemoryStream {
    readonly string mode, target;
    ExtractionTest(string mode, string target, byte[] bytes) : base(bytes) {
        this.mode = mode;
        this.target = target;
    }

    bool started;
    public override int Read(byte[] buffer, int offset, int count) {
        if (mode == "interrupt" || mode == "error") {
            if (!started) {
                started = true;
                for (int i = 0; i < count; ++i) buffer[offset+i] = 65;
                return count;
            }
            if (mode == "interrupt") Environment.Exit(73);
            throw new IOException("Synthetic interruption");
        }
        if (mode == "race" && Position == 0) File.WriteAllText(target, "other writer");
        return base.Read(buffer, offset, count);
    }

    static int Main(string[] args) {
        var target = args[1];
        var bytes = new byte[] {65,66,67};
        try {
            using (var stream = new ExtractionTest(args[0], target, bytes))
                Setup.WriteNewFile(target, stream, long.Parse(args[2]), args[3]);
            return 0;
        } catch (InvalidDataException) { return 74; }
        catch (IOException) { return 75; }
    }
}
"""


@pytest.mark.skipif(os.name != "nt", reason="Windows installer")
def test_interrupted_extraction_retries_without_overwriting_other_files(tmp_path):
    exe = _compile(tmp_path, _EXTRACT, "ExtractionTest")
    home = tmp_path / "Factory Beta"
    target = home / "app-000000000000" / "tools" / "tool.exe"
    target.parent.mkdir(parents=True)
    keep = home / "data" / "sample"
    keep.parent.mkdir()
    keep.write_bytes(b"untouched")
    digest = hashlib.sha256(b"ABC").hexdigest()

    def run(mode, length=3, sha=digest):
        return subprocess.run([exe, mode, target, str(length), sha], timeout=15).returncode

    assert run("interrupt") == 73
    assert not list(target.parent.iterdir())
    leftover, = home.glob(".unpack-*.tmp")
    partial = leftover.read_bytes()
    assert partial and set(partial) == {65}
    assert run("error") == 75
    assert run("wrong-size", length=4) == 74
    assert run("wrong-hash", sha="0" * 64) == 74
    assert not target.exists()
    assert run("retry") == 0
    assert target.read_bytes() == b"ABC"
    target.write_bytes(b"AB")
    assert run("unexpected-prefix") == 75
    assert target.read_bytes() == b"AB"
    target.unlink()
    assert run("race") == 75
    assert target.read_bytes() == b"other writer"
    assert list(home.glob(".unpack-*.tmp")) == [leftover]
    assert leftover.read_bytes() == partial
    assert keep.read_bytes() == b"untouched"
