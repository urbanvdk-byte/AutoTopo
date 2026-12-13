"""Extract crown candidates from the Meta/WRI height windows in region.py."""
from pathlib import Path
import cv2
import numpy as np

out=Path('data/canopy')
out.mkdir(exist_ok=True,parents=True)
for y in range(12008,12040):
    raw=np.fromfile(f'/tmp/heights-{y}',dtype=np.uint8).reshape(-1,20496)
    raw[raw>80]=0
    top=0 if y==12032 else 8
    for x in range(28380,28400):
        i=(x-28380)*1024
        tile=raw[:,i:i+1040]
        smooth=cv2.GaussianBlur(tile.astype('float32'),(7,7),1.25)
        # Deterministic tie break on plateaus. Discard isolated pixels and flat patches.
        score=smooth+np.random.default_rng(y*32768+x).random(tile.shape,dtype=np.float32)*.0001
        peak=(score==cv2.dilate(score,np.ones((11,11),'uint8')))&(smooth>=3.5)
        peak &= (smooth-cv2.blur(smooth,(13,13)))>1.3
        v,u=np.nonzero(peak[top:top+1024,8:1032])
        h=np.rint(smooth[v+top,u+8]).astype(int)
        # 10 bits for each coordinate, then metres of smoothed canopy height.
        (u+(v<<10)+(h<<20)).astype('<u4').tofile(out/f'{x}-{y}.bin')

import json
index={f.stem:np.fromfile(f,'<u4').tolist() for f in sorted(out.glob('*.bin'))}
Path('data/peaks.json').write_text(json.dumps(index,separators=(',',':')))
