import os,struct,sys
from pathlib import Path
from collections import Counter
items={}
for p in Path(sys.argv[1]).rglob('*'):
    if not p.is_file() or p.is_symlink(): continue
    with p.open('rb') as f:
        h=f.read(32)
        if h[:4]!=b'\xcf\xfa\xed\xfe': continue
        for i in range(struct.unpack('<I',h[16:20])[0]):
            cmd,size=struct.unpack('<II',f.read(8))
            data=f.read(size-8)
            if cmd in (0x24,0x32):
                v=struct.unpack_from('<I',data,4 if cmd==0x32 else 0)[0]
                items[p.name]=(v>>16,(v>>8)&255)
print(Counter(items.values()))
print(sorted(items.items(),key=lambda i:i[1], reverse=True)[:8])
