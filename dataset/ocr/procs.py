import psutil


def tree(root: psutil.Process) -> list[psutil.Process]:
    try:
        return [root, *root.children(recursive=True)]
    except psutil.Error:
        return []


def tree_rss(pid: int) -> int:
    try:
        root = psutil.Process(pid)
    except psutil.Error:
        return 0
    total = 0
    for proc in tree(root):
        try:
            total += proc.memory_info().rss
        except psutil.Error:
            pass
    return total


class TreeSampler:
    def __init__(self):
        self._cache: dict[int, psutil.Process] = {}

    def sample(self, pid: int) -> tuple[float, int]:
        try:
            root = self._cache.setdefault(pid, psutil.Process(pid))
        except psutil.Error:
            return 0.0, 0
        cpu, rss = 0.0, 0
        for proc in tree(root):
            proc = self._cache.setdefault(proc.pid, proc)
            try:
                cpu += proc.cpu_percent(None)
                rss += proc.memory_info().rss
            except psutil.Error:
                self._cache.pop(proc.pid, None)
        return cpu, rss
