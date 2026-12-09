"""学习短卷积核。训练使用 CPU PyTorch；外层以采集日期切分，增强只施于训练集。"""
import csv,json,sys
from pathlib import Path
import numpy as np
import torch
from torch import nn
from torch.nn import functional as F
from 训练数据 import HERE,ROOT,SHORT,OUT,collect


class Net(nn.Module):
    def __init__(self):
        super().__init__()
        self.c1=nn.Conv1d(8,24,5,padding=2);self.c2=nn.Conv1d(24,32,5,padding=2);self.c3=nn.Conv1d(32,32,3,padding=1)
        self.fc=nn.Linear(166,48);self.head=nn.Linear(48,10)
    def forward(self,x,amp):
        norms=torch.stack((x[:,:,:3].norm(dim=2),x[:,:,3:].norm(dim=2)),dim=2)
        x=torch.cat((x,norms),dim=2).transpose(1,2)
        x=F.avg_pool1d(F.relu(self.c1(x)),2);x=F.relu(self.c2(x));x=F.relu(self.c3(x))
        x=torch.cat((x.reshape(len(x),32,4,5).mean(dim=3).reshape(len(x),-1),x.amax(dim=2),amp),dim=1)
        return self.head(F.dropout(F.relu(self.fc(x)),.2,training=self.training))


def tensor(a):return torch.tensor(np.asarray(a).tolist(),dtype=torch.float32)


def fitnet(raw,amp,y,groups,reverse):
    torch.manual_seed(1226);rng=np.random.default_rng(1226);net=Net()
    mu=amp.mean(axis=0);sd=amp.std(axis=0)+.1
    X=tensor(raw);A=tensor(np.clip((amp-mu)/sd,-5,5));Y=torch.tensor(y.tolist(),dtype=torch.long)
    probability=np.zeros(len(y))
    for k in range(10):
        days=np.unique(groups[y==k])
        for d in days:
            take=(y==k)&(groups==d);probability[take]=1/(10*len(days)*take.sum())
    opt=torch.optim.AdamW(net.parameters(),lr=.002,weight_decay=.005)
    for step in range(600):
        ids=rng.choice(len(y),40,replace=True,p=probability/probability.sum())
        pick=torch.tensor(ids.tolist(),dtype=torch.long)
        x=X[pick].clone();a=A[pick].clone()
        if reverse:
            mask=torch.tensor(((y[ids]==0)&(rng.random(len(ids))<.25)).tolist(),dtype=torch.bool)
            x[mask]=x[mask].flip(dims=[1]);x[mask,:,3:]*=-1
        # One common time deformation and one small rotation per trace, shared across axes.
        t=torch.linspace(0,1,40)[None,:].expand(len(x),-1)
        q=(t**torch.exp(.14*torch.randn(len(x),1))*39+torch.randn(len(x),1)*.7).clamp(0,39)
        left=q.long();right=(left+1).clamp_max(39);j=torch.arange(len(x))[:,None]
        x=x[j,left]+(q-left)[:,:,None]*(x[j,right]-x[j,left])
        axis=.13*torch.randn(len(x),1,3)
        x=torch.cat([part+torch.cross(axis.expand_as(part),part,dim=2) for part in (x[:,:,:3],x[:,:,3:])],dim=2)
        x+=torch.randn_like(x)*.035;a+=torch.randn_like(a)*.20
        loss=F.cross_entropy(net(x,a),Y[pick],label_smoothing=.055)
        opt.zero_grad();loss.backward();opt.step()
        if step==420:
            for part in opt.param_groups:part["lr"]=.0007
    return net.eval(),mu,sd


def scores(head,raw,amp):
    net,mu,sd=head
    with torch.no_grad():
        return np.array(net(tensor(raw),tensor(np.clip((amp-mu)/sd,-5,5))).softmax(dim=1).tolist())


def run(base):
    from 十类波形 import representation
    from 归档试次 import archive_records
    from 最终跨场模型 import Reader as V32,RECENT
    torch.set_num_threads(1);torch.set_num_interop_threads(1)
    data=collect();good=[r for r in data if not r[-1]]
    feats=[representation(x,l,h) for _,_,_,_,x,l,h,_ in good];amp=np.stack([a[2] for a in feats])
    y=np.array([r[3] for r in good]);g=np.array([r[1] for r in good]);formal=np.array([r[0]!="校准" for r in good])
    best=None;log=[]
    for pose,reverse in [(0,False),(1,False),(1,True)]:
        X=np.stack([f[pose] for f in feats]);S=np.zeros((len(X),10))
        for day in np.unique(g):
            tr=g!=day;S[~tr]=scores(fitnet(X[tr],amp[tr],y[tr],g[tr],reverse),X[~tr],amp[~tr])
        pred=S.argmax(1);rec=[np.mean(pred[formal&(y==k)]==k) for k in range(10)]
        key=(np.mean(rec),np.mean([rec[0],rec[9]]))
        log.append(dict(重力对齐=pose,模拟反向=reverse,宏召回=float(key[0]),正确=int(sum(formal&(pred==y)))))
        print(log[-1],flush=True)
        if best is None or key>best[0]:best=key,pose,reverse,S
    _,pose,reverse,S=best;X=np.stack([f[pose] for f in feats])
    head=fitnet(X,amp,y,g,reverse);net,mu,sd=head
    gap=np.sort(S,axis=1)[:,-1]-np.sort(S,axis=1)[:,-2];pred=S.argmax(1)
    wrong=formal&(pred!=y)
    reject=float(np.quantile(gap[formal],.05));override=float(np.quantile(gap[wrong],.9)) if wrong.any() else .05
    params={name:np.array(v.tolist(),dtype=np.float32) for name,v in net.state_dict().items()}
    np.savez_compressed(OUT/"短卷积参数.npz",**params,pose=pose,mean=mu,scale=sd,reject=reject,override=override,
                        ids=np.array([r[2] for r in good]))
    new=[(SHORT,3,r["试次"],r["真值"],x,r["down"],r["up"],r["判定"]=="采集异常") for r,x in archive_records(ROOT/SHORT)]
    oof={r[2]:(int(pred[i]),gap[i]) for i,r in enumerate(good)}
    assert not set(oof).intersection(r[2] for r in new)
    baseline=V32(base/"抗扰模型.npz",base/"端点判别参数.json",HERE/"零九复核参数.npz",RECENT)
    results=[];summary={}
    for group,day,uid,truth,x,l,h,bad in data+new:
        if group=="校准":continue
        old=q=margin=direct=fused=None
        if not bad:
            v=baseline.classify(x,l,h);old=v["candidate"];bad=v["status"]=="采集异常"
            if group==SHORT:
                ft=representation(x,l,h);s=scores(head,ft[pose][None,:],ft[2][None,:])[0];order=np.argsort(s)[::-1]
                q=int(order[0]);margin=float(s[q]-s[order[1]])
            else:q,margin=oof[uid]
            if not bad:
                direct=q if margin>=reject else None
                fused=q if margin>override else old
        counts=summary.setdefault(group,{m:[0,0,0,0] for m in ("v3.2","短卷积","强证据复核")})
        for name,val in zip(counts,(old,direct,fused)):
            counts[name][3 if bad else 2 if val is None else 0 if val==truth else 1]+=1
        results.append([group,uid,truth,bad,old,q,margin,direct,fused])
    with (OUT/"短卷积对照.csv").open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.writer(f);w.writerow("场次 试次 真值 异常 v3.2 卷积候选 间隔 候选首判 强证据复核".split());w.writerows(results)
    (OUT/"短卷积结果.json").write_text(json.dumps(dict(候选=log,采用=[pose,reverse],结果=summary),ensure_ascii=False,indent=2),encoding="utf-8")
    print(summary,flush=True)


if __name__=="__main__":
    OUT.mkdir(parents=True,exist_ok=True)
    run(HERE)
