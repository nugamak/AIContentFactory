"""Exercise the native installer layout without opening a window or installing a payload."""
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
                if (form.Controls.OfType<Button>().Min(c => c.Top) > muse.Top) {
                    if (muse.Bottom > form.Controls.OfType<Button>().Min(c => c.Top) ||
                        muse.Width < muse.PreferredSize.Width || muse.Height < muse.PreferredSize.Height) return 3;
                    gpu.Checked = true;
                    muse.Checked = true;
                    if (form.Controls.OfType<CheckBox>().Any(c => c != muse && (c.Checked || c.Enabled))) return 4;
                    muse.Checked = false;
                    if (!gpu.Enabled) return 5;
                }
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


@pytest.mark.skipif(os.name != "nt", reason="Windows Forms installer")
@pytest.mark.parametrize("cycle", ["", "a" * 64], ids=["standard", "local-cycle"])
def test_installer_gpu_label(tmp_path, cycle):
    root = Path(__file__).resolve().parents[1]
    code = (root / "tools/windows_beta/Setup.cs").read_text(encoding="utf-8")
    setup = tmp_path / "Setup.cs"
    code = code.replace("@PAYLOAD@", "0" * 64).replace("@CYCLE@", cycle)
    setup.write_text(code.replace("@DISCOVERY@", "true" if cycle else "false"), encoding="utf-8-sig")
    probe = tmp_path / "LayoutTest.cs"
    probe.write_text(_LAYOUT, encoding="utf-8")
    compiler = Path(os.environ["SystemRoot"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    exe = tmp_path / "layout.exe"
    subprocess.run(
        [compiler, "/nologo", "/main:LayoutTest", "/platform:x64",
         "/r:System.IO.Compression.dll", "/r:Microsoft.CSharp.dll", "/r:System.Drawing.dll",
         "/out:" + str(exe), setup, probe],
        check=True, timeout=45,
    )
    subprocess.run([exe], check=True, timeout=15)
