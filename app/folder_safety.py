"""共享目录保护规则，无启动、写文件或创建日志等副作用。"""
import os
import stat

SHORTCUT_TYPES = ("link", "program")


def path_key(path: str) -> str:
    return os.path.normcase(os.path.abspath(path))


def removable_folders(selected, items, base=None):
    """只允许移除本应用生成的目录。不得连带移除其他绑定、程序或其上级目录。"""
    candidates = [it["folder"] for it in selected if it.get("folder_source") == "generated"
                  and it.get("folder") and it["type"] not in SHORTCUT_TYPES]
    if not candidates:
        return []
    root = path_key(os.path.realpath(base)) if base else None
    removing = {it["id"] for it in selected}
    protected = set()
    for item in items:
        folder = item.get("folder")
        if folder and (item.get("folder_source") != "generated" or item["id"] not in removing):
            protected.add(path_key(os.path.realpath(folder)))
        if item.get("program_path"):
            protected.add(path_key(os.path.realpath(item["program_path"])))
    result = []
    for path in dict.fromkeys(candidates):
        # Python 3.8 没有 isjunction。拒绝任何重解析点，读取失败时也保留目录。
        try:
            info = os.lstat(path)
        except (OSError, ValueError):
            continue
        if not stat.S_ISDIR(info.st_mode) or info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            continue
        key = path_key(os.path.realpath(path))
        if os.path.dirname(key) == key:
            continue
        if root and (key == root or not key.startswith(os.path.join(root, ""))):
            continue
        if any(key == p or p.startswith(os.path.join(key, ""))
               or key.startswith(os.path.join(p, "")) for p in protected):
            continue
        result.append(path)
    return result
