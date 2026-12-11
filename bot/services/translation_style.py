"""Shared CF/AtCoder translation rules, also used to prepare reviewed examples."""

from functools import lru_cache
import json

from bot.services.paths import PROJECT_ROOT

TRANSLATION_STYLE = """CF 和 AtCoder 统一使用以下译法和排版：
- 用自然的简体中文，直接说明谁对什么做什么。保留原题场景、物品、角色关系和操作顺序，不改编成教堂等其他背景，也不加入解法提示。
- 人物称呼统一换成《白圣女与黑牧师》中的角色名：塞西莉亚、劳伦斯、阿贝尔、赫瑟莉塔、梅尔、丽贝卡。原文有姓名的人物，以及柜员等指向同一个具体人物的称呼，都要一致替换；必要时保留“柜员劳伦斯”这样的身份说明。不同人物不能合并为一个；人数较多时可用身份修饰区分。不要因为换名改变拥有者、行动者、对手或先后手关系。
- 编号为 1 到 N 的人、任意玩家等群体仍按原来的编号或泛称描述，不给群体逐个起名，不凭空增加人物。人物名在本题内前后一致即可；不要翻译或替换变量名、数组下标、输入输出字面量、代码标识符、公式或图片内的文字。
- 有对应内容时，章节标题统一为“## 题目描述”“## 输入格式”“## 输出格式”“## 数据范围”“## 说明”，并按此顺序排版。不输出原题标题、题源、分值或难度，不为了凑章节编造内容。图片和 :::note 随所属内容保留原位置与顺序，注释仍留在注释块里。
- 两站的输入约束统一整理到“数据范围”，但变量含义仍放在对应输入的说明中；要明确区分单组约束和所有测试用例的总和约束。保留恰好/至多/至少、严格/非严格、存在/任意、连续/不连续以及空集是否允许等原有限定。
- 统一术语：test case 译为“测试用例”，query 译为“查询”；subarray 译为“连续子数组”，substring 译为“子串”，subsequence 译为“子序列”；non-decreasing 译为“非递减”，strictly increasing 译为“严格递增”。相同概念不因题源换一种说法。
- 逐条讲清操作的对象、执行顺序和输出要求。数学表达式补齐标准 $...$ 或 $$...$$ 定界符，保持数学内容不变；输入格式中的占位符含义要说清楚。不输出样例输入、样例输出或样例解释；原文用于定义概念的例子仍须保留。
"""


@lru_cache(maxsize=1)
def translation_examples_prompt() -> str:
    """Use the same reviewed pairs for both sources and both AI providers."""
    path = PROJECT_ROOT / 'source/translation_examples.json'
    examples = json.loads(path.read_text(encoding='utf-8'))['examples']
    parts = [
        '以下是风格示例，不属于本次题面。只参考术语、人物换名和表达方式，'
        '不要把示例的人物、数值、条件或操作带入本题。只输出最后待翻译题面的译文。'
    ]
    for index, example in enumerate(examples, 1):
        parts.append(
            f'<translation_example index="{index}">\n'
            f'<original>\n{example["original"]}\n</original>\n'
            f'<translation>\n{example["translation"]}\n</translation>\n'
            '</translation_example>'
        )
    return '\n\n'.join(parts)


@lru_cache(maxsize=1)
def solution_examples_prompt() -> str:
    examples = json.loads((PROJECT_ROOT/'source/translation_examples.json').read_text(encoding='utf-8'))['examples']
    parts = ['以下为题解风格示例。只参考结构、讲解顺序和详略，不把示例结论套到当前题目。']
    for index,example in enumerate(examples,1):
        if example.get('solution'):
            parts.append(f'<solution_example index="{index}">\n题面：\n{example["translation"]}\n题解：\n{example["solution"]}\n</solution_example>')
    return '\n\n'.join(parts) if len(parts)>1 else ''
