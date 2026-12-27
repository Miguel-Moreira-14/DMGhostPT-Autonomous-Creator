"""Temporary W8GS exposure through DirectShow. No graph, file or registry settings."""
from contextlib import contextmanager, ExitStack
import ctypes as ct
from uuid import UUID

Ptr=ct.c_void_p
Long=ct.c_long
Ref=ct.POINTER(Long)


def guid(value):
    return ct.create_string_buffer(UUID(value).bytes_le,16)


def method(p,index,*types):
    address=ct.cast(p,ct.POINTER(ct.POINTER(Ptr)))[0][index]
    return ct.WINFUNCTYPE(Long,Ptr,*types)(address)


def release(p):
    method(p,2)(p)


def check(hr):
    if hr<0:
        raise OSError(f"DirectShow HRESULT {hr & 0xffffffff:08X}")


@contextmanager
def controls(source):
    ole=ct.OleDLL("ole32")
    with ExitStack() as stack:
        ole.CoInitializeEx(None,2)
        stack.callback(ole.CoUninitialize)
        system,devices,ctx=Ptr(),Ptr(),Ptr()
        ole.CoCreateInstance(guid("62BE5D10-60EB-11D0-BD3B-00A0C911CE86"),None,1,
                             guid("29840822-5B84-11D0-BD3B-00A0C911CE86"),ct.byref(system))
        stack.callback(release,system)
        check(method(system,3,Ptr,Ptr,Long)(system,guid("860BB310-5D01-11D0-BD3B-00A0C911CE86"),ct.byref(devices),0))
        if not devices:
            raise OSError("Sem câmaras DirectShow.")
        stack.callback(release,devices)
        ole.CreateBindCtx(0,ct.byref(ctx))
        stack.callback(release,ctx)
        while True:
            item=Ptr()
            if method(devices,3,Long,Ptr,Ptr)(devices,1,ct.byref(item),None)!=0:
                raise OSError("Câmara W8GS não encontrada.")
            stack.callback(release,item)
            name=Ptr()
            if method(item,20,Ptr,Ptr,Ptr)(item,ctx,None,ct.byref(name))<0:
                continue
            try:
                match=ct.wstring_at(name).replace(":","_").casefold()==source.casefold()
            finally:
                ole.CoTaskMemFree(name)
            if match:
                break
        base=Ptr()
        check(method(item,8,Ptr,Ptr,Ptr,Ptr)(item,ctx,None,guid("56A86895-0AD4-11CE-B03A-0020AF0BA770"),ct.byref(base)))
        stack.callback(release,base)
        result={}
        for kind,iid in (("camera","C6E13370"),("proc","C6E13360")):
            interface=Ptr()
            if method(base,0,Ptr,Ptr)(base,guid(iid+"-30AC-11D0-A18C-00A0C9118956"),ct.byref(interface))>=0:
                stack.callback(release,interface)
                result[kind]=interface
        yield result


def read(p,key):
    v,flags=Long(),Long()
    check(method(p,5,Long,Ref,Ref)(p,key,ct.byref(v),ct.byref(flags)))
    return v.value,flags.value


def limits(p,key):
    vals=[Long() for i in range(5)]
    check(method(p,3,Long,Ref,Ref,Ref,Ref,Ref)(p,key,*(ct.byref(v) for v in vals)))
    return tuple(v.value for v in vals)


def write(p,key,value,flags):
    check(method(p,4,Long,Long,Long)(p,key,value,flags))


@contextmanager
def temporary(source,low_light,portrait=False):
    # Keep the filter alive until FFmpeg closes, restore even on encoder failure.
    with controls(source) as interfaces:
        p=interfaces["camera"]
        exposure=read(p,4)
        gain=interfaces.get("proc")
        plan=[(p,4,exposure,-5 if low_light else -6)]
        if portrait:
            if not gain:
                raise OSError("Controlos de ganho e gama da W8GS indisponíveis.")
            plan.extend([(gain,9,read(gain,9),100),(gain,5,read(gain,5),160)])
        elif low_light and gain:
            lo,hi,step,_,caps=limits(gain,9)
            if step>0 and caps&2:
                previous=read(gain,9)
                plan.append((gain,9,previous,max(previous[0],lo+int(.68*(hi-lo)/step)*step)))
        with ExitStack() as restore:
            def reset(p,key,old):
                if old[1]==1:
                    try:
                        write(p,key,old[0],2)
                    finally:
                        write(p,key,*old)
                else:
                    write(p,key,*old)
                now=read(p,key)
                if now[1]!=old[1] or (old[1]==2 and now[0]!=old[0]):
                    raise OSError("Verifica a reposição dos controlos da W8GS.")
            for interface,key,old,value in plan:
                lo,hi,step,_,caps=limits(interface,key)
                if not (caps&2 and lo<=value<=hi):
                    raise OSError("Perfil incompatível com a W8GS. Escolhe Original.")
                restore.callback(reset,interface,key,old)
                write(interface,key,value,2)
                if read(interface,key)!=(value,2):
                    raise OSError("A W8GS não confirmou a exposição ou ganho.")
            yield interfaces

