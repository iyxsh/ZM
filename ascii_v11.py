import sys
sys.path.insert(0, '.')
from PIL import Image
import numpy as np
import extract_seals_v11 as v

# 写一个 ASCII 简化版
def ascii_seal(path, name, cols=80, rows=24):
    im = Image.open(path).convert('L').resize((cols, rows))
    a = np.asarray(im, dtype=np.float32)
    out = []
    for y in range(rows):
        line = ''
        for x in range(cols):
            line += '#' if a[y, x] < 200 else ' '
        out.append(line.rstrip())
    print(f'=== {name} ({im.size[0]}x{im.size[1]}) ===')
    print('\n'.join(out))

for name in ['公章','合同','财务','发票','私章']:
    ascii_seal(f'seals_v11/{name}_seal.png', name, 100, 35)
    print()
