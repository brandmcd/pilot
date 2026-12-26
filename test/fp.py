# fresh control sessions, takeover check on: is the first keystroke mistaken for a person?
import subprocess,json,os,sys
def hw(): return sum(sum(int(n) for n in l.split()[1:] if n.isdigit()) for l in open("/proc/interrupts") if "i8042" in l or "SYNA" in l)
for i in range(8):
    p=subprocess.Popen(["/usr/bin/python3","/tmp/pilot-t/app/daemon.py"],stdin=-1,stdout=-1)
    r=lambda:(lambda h:(h,p.stdout.read(h["size"])))(json.loads(p.stdout.readline()))
    r(); out=[]
    for acts in ([],[["key","ctrl+a"],["type","x"]],[["type","the quick brown fox jumps over the lazy dog"]],[["key","enter"]]):
        a=hw(); p.stdin.write((json.dumps({"actions":acts,"force":False})+"\n").encode()); p.stdin.flush(); h,_=r()
        out.append((bool(h.get("problem")), hw()-a))
    print("(stopped, real key/touch events):",out,flush=True); p.stdin.close(); p.wait()
