import sys
sys.path.insert(0, '.')
from PIL import Image
import numpy as np

def show(path, name, cols=90, rows=35):
    im = Image.open(path).convert('L').resize((cols, rows))
    a = np.asarray(im, dtype=np.float32)
    out = []
    for y in range(rows):
        line = ''
        for x in range(cols):
            line += '#' if a[y, x] < 220 else ' '
        out.append(line.rstrip())
    print(f'=== {name} ===')
    print('\n'.join(out))
    print()

for n in ['公章','合同','财务','发票','私章']:
    show(f'seals_v12/{n}_seal.png', n, 100, 38)