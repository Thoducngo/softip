"""Dedicated Chromium app window. Window operations are restricted to this instance."""
from __future__ import annotations
import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import secrets
import subprocess
import sys
import threading
import time
import urllib.parse


class NativeWindows:
    def __init__(self):
        self.api=ctypes.WinDLL("user32",use_last_error=True)
        signatures={
            "IsWindow":([wintypes.HWND],wintypes.BOOL),
            "IsWindowVisible":([wintypes.HWND],wintypes.BOOL),
            "IsZoomed":([wintypes.HWND],wintypes.BOOL),
            "GetWindowTextLengthW":([wintypes.HWND],ctypes.c_int),
            "GetWindowTextW":([wintypes.HWND,wintypes.LPWSTR,ctypes.c_int],ctypes.c_int),
            "GetWindowThreadProcessId":([wintypes.HWND,ctypes.POINTER(wintypes.DWORD)],wintypes.DWORD),
            "SetPropW":([wintypes.HWND,wintypes.LPCWSTR,wintypes.HANDLE],wintypes.BOOL),
            "GetPropW":([wintypes.HWND,wintypes.LPCWSTR],wintypes.HANDLE),
            "ShowWindow":([wintypes.HWND,ctypes.c_int],wintypes.BOOL),
            "PostMessageW":([wintypes.HWND,wintypes.UINT,wintypes.WPARAM,wintypes.LPARAM],wintypes.BOOL),
            "GetWindowLongW":([wintypes.HWND,ctypes.c_int],wintypes.LONG),
            "SetWindowLongW":([wintypes.HWND,ctypes.c_int,wintypes.LONG],wintypes.LONG),
            "SetWindowPos":([wintypes.HWND,wintypes.HWND,ctypes.c_int,ctypes.c_int,ctypes.c_int,ctypes.c_int,wintypes.UINT],wintypes.BOOL),
            "ReleaseCapture":([],wintypes.BOOL),
        }
        for name,(args,result) in signatures.items():
            fn=getattr(self.api,name);fn.argtypes=args;fn.restype=result

    def pid(self,handle):
        pid=wintypes.DWORD();self.api.GetWindowThreadProcessId(handle,ctypes.byref(pid));return pid.value

    def find(self,title):
        found=[]
        callback_type=ctypes.WINFUNCTYPE(wintypes.BOOL,wintypes.HWND,wintypes.LPARAM)
        @callback_type
        def visit(handle,_):
            if self.api.IsWindowVisible(handle):
                size=self.api.GetWindowTextLengthW(handle)
                text=ctypes.create_unicode_buffer(size+1);self.api.GetWindowTextW(handle,text,size+1)
                if title in text.value:found.append(handle)
            return True
        self.api.EnumWindows.argtypes=[callback_type,wintypes.LPARAM];self.api.EnumWindows.restype=wintypes.BOOL
        self.api.EnumWindows(visit,0)
        return found

    def bind(self,handle,key):
        if not self.api.SetPropW(handle,key,1):return False
        style=self.api.GetWindowLongW(handle,-16)
        self.api.SetWindowLongW(handle,-16,style & ~0x00C00000)
        self.api.SetWindowPos(handle,None,0,0,0,0,0x0037)
        return True

    def valid(self,handle,pid,key):
        return bool(handle and self.api.IsWindow(handle) and self.pid(handle)==pid and self.api.GetPropW(handle,key)==1)

    def maximized(self,handle):
        return bool(self.api.IsZoomed(handle))

    def show(self,handle,command):
        self.api.ShowWindow(handle,command)

    def close(self,handle):
        self.api.PostMessageW(handle,0x0010,0,0)

    def drag(self,handle):
        self.api.ReleaseCapture()
        self.api.PostMessageW(handle,0x00A1,2,0)


class DesktopWindow:
    def __init__(self,on_close,native=None):
        self.token=secrets.token_urlsafe(24)
        self.property="SoftIP.Window."+self.token
        self.on_close=on_close
        self.native=native
        self.handle=0;self.pid=0;self.started=False
        self.lock=threading.RLock()

    def launch(self,url):
        if sys.platform!="win32":return False
        candidates=[
            Path(os.environ.get("PROGRAMFILES",r"C:\Program Files"))/"Google/Chrome/Application/chrome.exe",
            Path(os.environ.get("PROGRAMFILES(X86)",r"C:\Program Files (x86)"))/"Microsoft/Edge/Application/msedge.exe",
            Path(os.environ.get("PROGRAMFILES",r"C:\Program Files"))/"Microsoft/Edge/Application/msedge.exe",
        ]
        browser=next((p for p in candidates if p.is_file()),None)
        host=Path(__file__).resolve().parent/"desktop_runtime"/"SoftIPWindow.exe"
        if browser is None and not host.is_file():return False
        try:
            self.native=NativeWindows()
            app_id=ctypes.WinDLL("shell32").SetCurrentProcessExplicitAppUserModelID
            app_id.argtypes=[wintypes.LPCWSTR];app_id.restype=ctypes.c_long
            app_id("ThodNgo.SoftIP")
            profile=Path(os.environ.get("LOCALAPPDATA",str(Path.home()/"AppData/Local")))/"SoftIP"/"DesktopGlassDesk"
            profile.mkdir(parents=True,exist_ok=True)
            parts=urllib.parse.urlsplit(url)
            query=urllib.parse.parse_qs(parts.query);query["desktop_token"]=[self.token]
            target=urllib.parse.urlunsplit(parts._replace(query=urllib.parse.urlencode(query,doseq=True)))
            host=Path(__file__).resolve().parent/"desktop_runtime"/"SoftIPWindow.exe"
            if host.is_file():
                subprocess.Popen([str(host),target,str(profile/"WebView2")],cwd=str(host.parent),
                                 stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            else:
                subprocess.Popen([str(browser),"--app="+target,"--user-data-dir="+str(profile),
                                  "--no-first-run","--no-default-browser-check","--disable-session-crashed-bubble",
                                  "--window-size=1672,941"],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            self.started=True
            return True
        except (OSError,RuntimeError):
            return False

    def _valid(self):
        return bool(self.native and self.native.valid(self.handle,self.pid,self.property))

    def command(self,token,action):
        if not isinstance(token,str) or not secrets.compare_digest(token,self.token):
            raise ValueError("Yêu cầu cửa sổ không hợp lệ.")
        if action not in ("attach","minimize","toggle-maximize","drag"):
            raise ValueError("Thao tác cửa sổ không hợp lệ.")
        with self.lock:
            if not self.started or self.native is None:
                raise ValueError("Anh mở file EXE để sử dụng nút cửa sổ.")
            if action=="attach" and not self._valid():
                found=self.native.find("SoftIP — "+self.token)
                if len(found)!=1:return {"ready":False,"maximized":False}
                handle=found[0]
                if not self.native.bind(handle,self.property):return {"ready":False,"maximized":False}
                self.handle=handle;self.pid=self.native.pid(handle)
                threading.Thread(target=self._watch,daemon=True).start()
            if not self._valid():
                raise ValueError("Cửa sổ SoftIP đã đóng.")
            if action=="minimize":self.native.show(self.handle,6)
            elif action=="drag":self.native.drag(self.handle)
            elif action=="toggle-maximize":
                self.native.show(self.handle,9 if self.native.maximized(self.handle) else 3)
            return {"ready":True,"maximized":self.native.maximized(self.handle)}

    def _watch(self):
        while self._valid():time.sleep(.5)
        self.on_close()

    def close(self):
        with self.lock:
            if self._valid():self.native.close(self.handle)
