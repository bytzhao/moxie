"""
samples.py - hard-coded passages for the UI preview (dev/preview.py).

Passages are pre-segmented with spaces. Each word's pinyin is its first reading in the HSK
list, which is the right one for every word used here; check that when adding a passage.
"""

import re
from dataclasses import dataclass

from backend.schemas import VocabUnit
from data.hsk_vocab import HSK_VOCAB


@dataclass(frozen=True)
class Sample:
    words: str
    new_words: tuple[str, ...] = ()

    @property
    def text(self) -> str:
        return self.words.replace(" ", "")

    def units(self) -> list[VocabUnit]:
        """The answer key: fresh, ungraded units, one per word (punctuation left out)."""
        words = [word for word in self.words.split() if word in HSK_VOCAB]
        ids = {word: i for i, word in enumerate(dict.fromkeys(words), start=1)}
        return [
            VocabUnit(
                vocab_id=ids[word],
                chars=tuple(word),
                pinyin=tuple(re.findall(r".*?\d", pinyin_of(word))),
                error_type=(None,) * len(word),
            )
            for word in words
        ]

    def answer(self) -> list[str]:
        """The fully correct submission, one syllable per character."""
        return [syllable for unit in self.units() for syllable in unit.pinyin]

    def new_positions(self) -> list[int]:
        """Which characters belong to new words, skipping punctuation."""
        words = [word for word in self.words.split() if word in HSK_VOCAB]
        is_new = [word in self.new_words for word in words for _ in word]
        return [i for i, new in enumerate(is_new) if new]

    def hints(self) -> dict[str, str]:
        return {word: pinyin_of(word) for word in self.new_words}


def pinyin_of(word: str) -> str:
    return HSK_VOCAB[word][0].pinyin.lower()


# One per length on the landing page. Written by Claude in the 20-passage experiment
# (experiments/results/), so they look like what the real app produces.
BY_LENGTH = {
    "30-50": Sample(
        "各位 好 ！ 我 刚 在 墙 上 安装 了 一 台 新 电视 ， 还 挂 了 一 张 画儿 。 "
        "今天 晚上 播出 的 节目 很 有意思 ， 你们 来 看 吧 ！",
        ("安装",),
    ),
    "50-100": Sample(
        "我 朋友 打算 后年 在 农村 地区 创业 ， 卖 白菜 。 今天 他 开始 办理 手续 ， "
        "先 把 文件 整 好 。 电脑 显示 一切 顺利 ， 他 高兴 地 看 着 蓝色 的 天空 ， "
        "说 以后 还 要 为 孩子 们 建 一 所 学校 。",
        ("创业", "办理"),
    ),
    "100-150": Sample(
        "我 母亲 是 一 位 很 坚强 、 很 乐观 的 人 。 她 在 一 家 服装 公司 工作 ， "
        "经验 非常 丰富 。 上周 ， 公司 让 她 调查 国内 市场 。 她 向 许多 经营 者 "
        "打听 情况 ， 还 试验 了 几 种 新 布 。 昨天 下班 后 ， 我 买 了 一 束 花 ， "
        "在 公司 前面 等 她 。 见面 后 ， 她 看到 我 衣服 上 有 一 条 线 ， 帮 我 拿 "
        "了 下来 ， 还 叫 我 多 穿 衣服 ， 预防 感冒 。 我 给 她 照 了 一 张 照片 ， "
        "她 笑 得 很 开心 。",
        ("坚强", "乐观", "预防"),
    ),
    "150-250": Sample(
        "上周 ， 我 在 一 本 杂志 里面 看到 一 个 故事 。 中国 东部 某 村 有 一 位 老 "
        "医生 ， 为了 克服 感冒 给 人们 带来 的 危害 ， 他 发明 了 一 种 新 药 。 试验 "
        "过程 中 存在 很 多 困难 ， 他 的 房子 又 旧 又 破 ， 可是 他 从来 没有 停止 "
        "工作 。 他 常 说 ： “ 只有 亲自 试 药 ， 我 才能 放心 。 ” 去年 ， 试验 终于 "
        "取得 胜利 ， 大家 集体 庆祝 。 目前 ， 这 种 药 正在 全国 推广 ， 推动 了 中医 "
        "的 发展 。 不过 ， 老人 已经 告别 工作 ， 回家 休息 了 。 他 笑 着 说 ： “ 再 "
        "不 休息 ， 我 怕 是 会 生病 的 ！ ”",
        ("克服", "危害", "亲自", "推广"),
    ),
}

# Hand-written, because none of the above has a ü. MISTAKES_ANSWER makes each kind of
# mistake (PinyinError) once.
MISTAKES = Sample("女儿 常常 去 中国 商店 买 绿色 的 衣服 。")
MISTAKES_ANSWER = (
    "nu3 er2 chnag2 chang2 qu4 zong1 guo2 shan1 dian4 mai4 - se4 de0 wo1 fu0"
)
