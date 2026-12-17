"""FFmpeg filter for a centered 2D camera move on one still."""


def push_in_filter(width, height, count, fps, *, scale_output=""):
    # Double resolution during the crop to reduce visible rounding of the center.
    # The smoothstep path holds its speed at zero at both endpoints.
    end = count - 1
    zoom = f"1/(1-0.2*pow(on/{end},2)*(3-2*on/{end}))"
    return (f"scale={2*width}:{2*height}:flags=lanczos:force_original_aspect_ratio=decrease:force_divisible_by=2{scale_output},"
            f"pad={2*width}:{2*height}:(ow-iw)/2:(oh-ih)/2,setsar=1,"
            f"zoompan=z='{zoom}':x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d={count}:s={width}x{height}:fps={fps},setsar=1")
