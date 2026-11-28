"""Which DRM security levels does the launched Chrome offer? (Netflix picks the highest available.)
usage: python tools/eme_probe.py [--gpu] [chrome flags...]   (closes the browser afterwards)"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from dubthai.audio_route import close_browser, launch_browser  # noqa: E402
from dubthai.browser_watch import CDP  # noqa: E402

JS = r"""(async()=>{
const ct='video/mp4; codecs="avc1.42E01E"'; const out={};
const tries=[['com.widevine.alpha','SW_SECURE_CRYPTO'],['com.widevine.alpha','SW_SECURE_DECODE'],
 ['com.widevine.alpha','HW_SECURE_DECODE'],['com.widevine.alpha','HW_SECURE_ALL'],
 ['com.widevine.alpha.experiment','HW_SECURE_ALL'],['com.microsoft.playready.recommendation','3000'],
 ['com.microsoft.playready.recommendation','2000']];
for(const [ks,rb] of tries){ try{ await navigator.requestMediaKeySystemAccess(ks,[{initDataTypes:['cenc'],
  videoCapabilities:[{contentType:ct,robustness:rb}]}]); out[ks+' '+rb]=true;}catch(e){out[ks+' '+rb]=false;} }
return out;})()"""


def main():
    gpu = "--gpu" in sys.argv
    extra = [a for a in sys.argv[1:] if a != "--gpu"]
    pid = launch_browser("chrome", "https://example.com", gpu=gpu, extra=["--remote-debugging-port=9336", *extra])
    try:
        cdp = CDP(9336)
        res = None
        for _ in range(20):
            time.sleep(0.5)
            res = cdp.eval(JS.replace("(async()=>", "(async()=>").strip(), timeout=10)
            if res:
                break
        print(json.dumps(res, indent=1))
    finally:
        close_browser(pid)
        time.sleep(3)
        os._exit(0)


if __name__ == "__main__":
    main()
