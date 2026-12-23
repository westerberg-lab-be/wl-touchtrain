"""HRNetV2-W18 with 68 heatmaps, as mmpose builds it from PrimateFace's published config, under the same names, so that its weights load."""
import torch, torch.nn as nn, torch.nn.functional as F
def cb(i,o,k,s=1,relu=True):
    l=[nn.Conv2d(i,o,k,s,k//2,bias=False),nn.BatchNorm2d(o)]
    return nn.Sequential(*l,nn.ReLU()) if relu else nn.Sequential(*l)
class Basic(nn.Module):
    def __init__(s,i,o):
        super().__init__(); s.conv1=nn.Conv2d(i,o,3,1,1,bias=False); s.bn1=nn.BatchNorm2d(o); s.conv2=nn.Conv2d(o,o,3,1,1,bias=False); s.bn2=nn.BatchNorm2d(o)
    def forward(s,x): return F.relu(x+s.bn2(s.conv2(F.relu(s.bn1(s.conv1(x))))))
class Bottle(nn.Module):
    def __init__(s,i,m):
        super().__init__(); o=4*m
        s.conv1=nn.Conv2d(i,m,1,bias=False); s.bn1=nn.BatchNorm2d(m); s.conv2=nn.Conv2d(m,m,3,1,1,bias=False); s.bn2=nn.BatchNorm2d(m)
        s.conv3=nn.Conv2d(m,o,1,bias=False); s.bn3=nn.BatchNorm2d(o)
        if i!=o: s.downsample=nn.Sequential(nn.Conv2d(i,o,1,bias=False),nn.BatchNorm2d(o))
    def forward(s,x):
        y=s.bn3(s.conv3(F.relu(s.bn2(s.conv2(F.relu(s.bn1(s.conv1(x))))))))
        return F.relu(y+(s.downsample(x) if hasattr(s,"downsample") else x))
class Fuse(nn.Module):
    def __init__(s,c):
        super().__init__(); s.branches=nn.ModuleList(nn.Sequential(*[Basic(w,w) for _ in range(4)]) for w in c)
        rows=[]
        for i in range(len(c)):
            row=[]
            for j in range(len(c)):
                if j>i: row.append(nn.Sequential(nn.Conv2d(c[j],c[i],1,bias=False),nn.BatchNorm2d(c[i]),nn.Upsample(scale_factor=2**(j-i),mode="bilinear",align_corners=False)))
                elif j==i: row.append(nn.Identity())
                else: row.append(nn.Sequential(*[cb(c[j],c[i] if k==i-j-1 else c[j],3,2,k!=i-j-1) for k in range(i-j)]))
            rows.append(nn.ModuleList(row))
        s.fuse_layers=nn.ModuleList(rows)
    def forward(s,x):
        x=[b(v) for b,v in zip(s.branches,x)]
        return [F.relu(sum(f(v) for f,v in zip(row,x))) for row in s.fuse_layers]
class Backbone(nn.Module):
    def __init__(s):
        super().__init__(); w=[18,36,72,144]
        s.conv1=nn.Conv2d(3,64,3,2,1,bias=False); s.bn1=nn.BatchNorm2d(64); s.conv2=nn.Conv2d(64,64,3,2,1,bias=False); s.bn2=nn.BatchNorm2d(64)
        s.layer1=nn.Sequential(Bottle(64,64),*[Bottle(256,64) for _ in range(3)])
        s.transition1=nn.ModuleList([cb(256,18,3),nn.Sequential(cb(256,36,3,2))])
        s.transition2=nn.ModuleList([nn.Identity(),nn.Identity(),nn.Sequential(cb(36,72,3,2))])
        s.transition3=nn.ModuleList([nn.Identity()]*3+[nn.Sequential(cb(72,144,3,2))])
        s.stage2=nn.Sequential(Fuse(w[:2])); s.stage3=nn.Sequential(*[Fuse(w[:3]) for _ in range(4)]); s.stage4=nn.Sequential(*[Fuse(w) for _ in range(3)])
    def forward(s,x):
        x=F.relu(s.bn2(s.conv2(F.relu(s.bn1(s.conv1(x)))))); x=s.layer1(x)
        x=s.stage2([t(x) for t in s.transition1]); x=s.stage3(x+[s.transition2[2](x[-1])]); return s.stage4(x+[s.transition3[3](x[-1])])
class Head(nn.Module):
    def __init__(s):
        super().__init__(); s.conv_layers=nn.Sequential(nn.Conv2d(270,270,1),nn.BatchNorm2d(270),nn.ReLU()); s.final_layer=nn.Conv2d(270,68,1)
    def forward(s,x): return s.final_layer(s.conv_layers(x))
class Net(nn.Module):
    def __init__(s): super().__init__(); s.backbone=Backbone(); s.head=Head()
    def forward(s,x):
        f=s.backbone(x); return s.head(torch.cat([f[0]]+[F.interpolate(v,scale_factor=2**(k+1),mode="bilinear",align_corners=False) for k,v in enumerate(f[1:])],1))
