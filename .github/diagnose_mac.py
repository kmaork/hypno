# Temporary macOS diagnostics for hypno's pyinjector path; to be removed before merging.
import os
import subprocess
import sys
import time
from pathlib import Path

import hypno.api as api
from pyinjector import inject

python = getattr(sys, '_base_executable', sys.executable)
print(sys.version, python, api.INJECTION_LIB_PATH, flush=True)
subprocess.run(['lipo', '-info', str(api.INJECTION_LIB_PATH)])
subprocess.run(['codesign', '-dv', str(api.INJECTION_LIB_PATH)])
subprocess.run(['codesign', '-dv', '--entitlements', '-', os.path.realpath(python)])
lib = bytearray(api.INJECTION_LIB_PATH.read_bytes())
print('code markers', lib.count(api.CODE_START_MARKER), 'safe markers', lib.count(api.SAFE_MARKER), flush=True)
for resign in (True, False):
    for immediate in (False, True):
        tag = f'{int(resign)}{int(immediate)}'
        out = f'/tmp/hypno_diag_{tag}'
        if os.path.exists(out):
            os.unlink(out)
        target = subprocess.Popen([python, '-c', 'import time\nwhile True: time.sleep(0.05)'],
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        time.sleep(1)
        patched = bytearray(lib)
        api._patch_lib_code(patched, f'open({out!r}, "w").write("ran")'.encode())
        api._patch_lib_safe(patched, not immediate)
        path = Path(f'/tmp/hypno_diag_{tag}.so')
        path.write_bytes(patched)
        if resign:
            print('codesign:', subprocess.run(['codesign', '--force', '--sign', '-', str(path)],
                                              capture_output=True), flush=True)
        subprocess.run(['codesign', '--verify', '-v', str(path)])
        try:
            print('inject ->', inject(target.pid, str(path)), flush=True)
        except Exception as e:
            print('inject failed:', repr(e), flush=True)
        time.sleep(2)
        print(f'resign={resign} immediate={immediate}: ran={os.path.exists(out)} exit={target.poll()}', flush=True)
        subprocess.run(['ps', '-o', 'pid,stat,command', '-p', str(target.pid)])
        os.kill(target.pid, 18)  # SIGCONT on macOS
        time.sleep(2)
        print(f'  after SIGCONT: ran={os.path.exists(out)} exit={target.poll()}', flush=True)
        subprocess.run(['ps', '-o', 'pid,stat,command', '-p', str(target.pid)])
        subprocess.run(f'vmmap {target.pid} 2>&1 | grep -i hypno_diag', shell=True)
        target.kill()
        print('target stderr:', target.communicate()[1][-3000:], flush=True)
subprocess.run("log show --last 3m --style compact 2>/dev/null | grep -i -E 'hypno_diag|code signature|AMFI' | tail -30",
               shell=True)
