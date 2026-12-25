# Temporary macOS diagnostics for hypno's pyinjector path; to be removed before merging.
import os
import subprocess
import sys
import time
from pathlib import Path

import hypno.api as api
from pyinjector import inject


import ctypes
libc = ctypes.CDLL(None)
SELF = ctypes.c_uint.in_dll(libc, 'mach_task_self_').value


def task_of(pid):
    task = ctypes.c_uint()
    print('  task_for_pid ->', libc.task_for_pid(SELF, pid, ctypes.byref(task)))
    return task.value


def suspend_state(task):
    info = (ctypes.c_int * 12)()
    count = ctypes.c_uint(12)
    rv = libc.task_info(task, 20, info, ctypes.byref(count))  # MACH_TASK_BASIC_INFO
    threads = ctypes.POINTER(ctypes.c_uint)()
    nthreads = ctypes.c_uint()
    libc.task_threads(task, ctypes.byref(threads), ctypes.byref(nthreads))
    states = []
    for i in range(nthreads.value):
        tinfo = (ctypes.c_int * 10)()
        tcount = ctypes.c_uint(10)
        libc.thread_info(threads[i], 3, tinfo, ctypes.byref(tcount))  # THREAD_BASIC_INFO
        states.append(f'run_state={tinfo[6]} suspend={tinfo[8]}')
    return f'task_info rv={rv} task suspend_count={info[11]} threads=[{"; ".join(states)}]'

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
        task = task_of(target.pid)
        print('  ', suspend_state(task), flush=True)
        for _ in range(5):
            print('  task_resume ->', libc.task_resume(task))
        time.sleep(2)
        print(f'  after task_resume: ran={os.path.exists(out)} exit={target.poll()}', flush=True)
        print('  ', suspend_state(task), flush=True)
        subprocess.run(['ps', '-o', 'pid,stat,command', '-p', str(target.pid)])
        subprocess.run(f'vmmap {target.pid} 2>&1 | grep -i hypno_diag', shell=True)
        target.kill()
        print('target stderr:', target.communicate()[1][-3000:], flush=True)
subprocess.run("log show --last 3m --style compact 2>/dev/null | grep -i -E 'hypno_diag|code signature|AMFI' | tail -30",
               shell=True)
