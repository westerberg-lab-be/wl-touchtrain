"""Read a checkpoint's tensors and nothing else: any class not in the short list becomes an empty stand-in that is never run."""
import collections, pickle, types, torch
SEEN=set()
class Inert:
    def __init__(self,*a,**k): pass
    def __new__(cls,*a,**k): return object.__new__(cls)
    def __call__(self,*a,**k): return Inert()
    def __setstate__(self,s): pass
    def append(self,x): pass
    def extend(self,x): pass
    def __setitem__(self,k,v): pass
    def __hash__(self): return id(self)
OK={("collections","OrderedDict"):collections.OrderedDict,("torch._utils","_rebuild_tensor_v2"):torch._utils._rebuild_tensor_v2,
    ("torch._utils","_rebuild_parameter"):torch._utils._rebuild_parameter}
class U(pickle.Unpickler):
    def find_class(self,m,n):
        if (m,n) in OK: return OK[m,n]
        if m=="torch" and (n.endswith("Storage") or isinstance(getattr(torch,n,None),torch.dtype)): return getattr(torch,n)
        SEEN.add((m,n)); return Inert
P=types.ModuleType("p"); P.Unpickler=U; P.load=lambda f,**k:U(f,**k).load(); P.__name__="p"
def load(path): return torch.load(path,map_location="cpu",pickle_module=P,weights_only=False)
