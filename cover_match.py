"""网易云当前封面与候选专辑封面的轻量视觉匹配。

网易云 3.x 的 SMTC 有时不提供专辑名和真实时长。只凭“歌名 + 歌手”搜索会把
同名不同专辑/现场版混在一起，进而使用错误的时长、歌词时间轴和专辑照片。
这里直接比较播放器窗口里已经显示的封面与候选封面，只保存 48×48 的灰度
特征，不保存窗口截图，也不读取客户端私有数据。
"""
import numpy as np
from PIL import Image

GRID = 48
_Y, _X = np.mgrid[0:GRID, 0:GRID]
_DISK = ((_X - (GRID - 1) / 2.0) ** 2 + (_Y - (GRID - 1) / 2.0) ** 2) <= 22.0 ** 2


def _standardized(im):
    arr = np.asarray(im.convert("L").resize((GRID, GRID), Image.Resampling.BILINEAR), dtype=np.float32)
    values = arr[_DISK]
    values = (values - float(values.mean())) / (float(values.std()) + 1e-6)
    return tuple(float(round(v, 3)) for v in values)


def from_artwork(image):
    """正方形专辑封面的结构特征。"""
    return _standardized(image)


def from_artwork_variants(image):
    """候选封面的旋转不敏感特征：网易云播放时黑胶和封面会持续旋转。"""
    return tuple(_standardized(image.rotate(angle, resample=Image.Resampling.BICUBIC, expand=False))
                 for angle in range(0, 360, 15))


def from_window(image):
    """从网易云窗口截图的左侧唱片中心提取圆形封面区域。"""
    if image is None:
        return None
    h, w = image.shape[:2]
    if w < 600 or h < 400:
        return None
    # 3.x 的唱片中心与内圈封面半径随窗口宽度等比缩放；1057×752 实测中心为
    # (286, 369)，半径约 105 px。只取圆形封面内部，避开外圈、唱针和进度条。
    cx, cy, radius = int(round(w * .2706)), int(round(h * .4907)), max(40, int(round(w * .0993)))
    x0, y0, x1, y1 = cx - radius, cy - radius, cx + radius, cy + radius
    if x0 < 0 or y0 < 0 or x1 > w or y1 > h:
        return None
    return _standardized(Image.fromarray(image[y0:y1, x0:x1]))


def similarity(actual, candidate):
    """两份标准化灰度向量的相关系数，范围 -1..1；越大表示越可能是同一张封面。"""
    if not actual or not candidate or len(actual) != len(candidate):
        return -1.0
    a, b = np.asarray(actual, dtype=np.float32), np.asarray(candidate, dtype=np.float32)
    return float(np.dot(a, b) / max(1, len(a)))


def difference(actual, previous):
    if not actual or not previous or len(actual) != len(previous):
        return float("inf")
    return float(np.mean(np.abs(np.asarray(actual, dtype=np.float32) - np.asarray(previous, dtype=np.float32))))

