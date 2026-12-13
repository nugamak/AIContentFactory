"""Exercise the pinned Track-Anything preview blend only."""
import ast
import hashlib
import json
from pathlib import Path
import platform
import sys

import numpy as np

source = Path(sys.argv[1]).read_bytes()
node = next(x for x in ast.parse(source).body if isinstance(x,ast.FunctionDef) and x.name=="vis_add_mask")
space={"np":np}
exec(compile(ast.Module(body=[node],type_ignores=[]), "<pinned-Track-Anything>", "exec"),space)
image = np.full((2,2,3), 100, dtype=np.uint8)
background = np.array([[1,0],[1,1]])
contour = np.ones((2,2))
result = space["vis_add_mask"](image,background,contour,[200,0,0],[0,255,0],.5,.5)
assert result[0,0].tolist() == [100,100,100]
assert result[0,1].tolist() == [150,50,50]
assert image[0,1].tolist() == [150,50,50]
assert result.shape == (2,2,3)
print(json.dumps({
    "platform":platform.system(),"numpy":np.__version__,"sourceSha256":hashlib.sha256(source).hexdigest(),
    "background":result[0,0].tolist(),"foregroundPreview":result[0,1].tolist(),
    "outputShape":result.shape,"mutatedInput":True,"trackingStarted":False,
},indent=2))
