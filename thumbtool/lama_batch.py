import sys, torch, numpy as np
from PIL import Image
dev='mps' if torch.backends.mps.is_available() else 'cpu'
model=torch.jit.load('lama/big-lama.pt',map_location='cpu').eval()
try: model=model.to(dev)
except Exception: dev='cpu'
for i in sys.argv[1:]:
    img=np.array(Image.open(f'src/jpthumb_{i}.jpg').convert('RGB').resize((1280,720),Image.LANCZOS)).astype(np.float32)/255
    m=(np.array(Image.open(f'clean/{i}_mask.png').convert('L'))>127).astype(np.float32)
    with torch.no_grad():
        try: o=model(torch.from_numpy(img).permute(2,0,1)[None].to(dev),torch.from_numpy(m)[None,None].to(dev))[0].permute(1,2,0).cpu().numpy()
        except Exception as e:
            print('fallback cpu',e); model=model.to('cpu'); dev='cpu'
            o=model(torch.from_numpy(img).permute(2,0,1)[None],torch.from_numpy(m)[None,None])[0].permute(1,2,0).numpy()
    Image.fromarray(np.clip(o*255,0,255).astype(np.uint8)).save(f'clean/{i}.png'); print(i,flush=True)
