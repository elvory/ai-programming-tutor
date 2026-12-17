"""Reviewed, visible local exercises. No code or expected values originate from the client.

Each first row mirrors the catalog example. Subsequent rows form an independent
four-case regression suite. Rows are (focus, expected, *positional_inputs).
The 'pos' field for #141 describes the harness, not the student's signature.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Suite:
    slug: str
    method: str
    parameters: str
    comparison: str
    rows: tuple


SUITES = {
    1: Suite("two-sum", "twoSum", "nums target", "indices", (
        ("公开示例", [1, 2], [4, 1, 6], 7),
        ("两个相等的数", [0, 1], [3, 3], 6),
        ("负数目标", [0, 2], [-5, 12, -3, 0], -8),
        ("不能复用下标", [1, 3], [4, 7, 2, 1], 8),
        ("零和末位", [0, 3], [0, 1, 9, 0], 0),
    )),
    217: Suite("contains-duplicate", "containsDuplicate", "nums", "bool", (
        ("公开示例", True, [5, 8, 5]),
        ("单元素", False, [2]),
        ("全不相同", False, [3, -1, 0, 2]),
        ("相邻负数", True, [-2, -2, 0]),
        ("相距较远", True, [0, 1, 4, 5, 0]),
    )),
    242: Suite("valid-anagram", "isAnagram", "s t", "bool", (
        ("公开示例", True, "silent", "listen"),
        ("单个字符", True, "x", "x"),
        ("相同字符集不同计数", False, "aab", "abb"),
        ("重复字符重排", True, "aaabcc", "cacaba"),
        ("长度不同", False, "ab", "abc"),
    )),
    49: Suite("group-anagrams", "groupAnagrams", "strs", "groups", (
        ("公开示例", [["ab", "ba"], ["cd", "dc"], ["a"]], ["ab", "ba", "cd", "dc", "a"]),
        ("空字符串", [[""]], [""]),
        ("重复值保留次数", [["ab", "ba", "ab"], ["", ""]], ["ab", "", "ba", "ab", ""]),
        ("字符频次不同", [["aab", "aba"], ["abb", "bab"]], ["aab", "abb", "aba", "bab"]),
        ("单词各自成组", [["a"], ["ab"], ["abc"]], ["ab", "abc", "a"]),
    )),
    125: Suite("valid-palindrome", "isPalindrome", "s", "bool", (
        ("公开示例", True, "No lemon, no melon!"),
        ("过滤后为空", True, " .!? "),
        ("混合大小写和数字", True, "1,Aa:1"),
        ("数字不能被忽略", False, "0P"),
        ("内部不对称", False, "abca"),
    )),
    3: Suite("longest-substring-without-repeating-characters", "lengthOfLongestSubstring", "s", "int", (
        ("公开示例", 4, "pwwkewx"),
        ("空输入", 0, ""),
        ("连续重复", 1, "aaaa"),
        ("重复位置已在窗外", 2, "abba"),
        ("最优片段跨过中间重复", 5, "tmmzuxt"),
    )),
    11: Suite("container-with-most-water", "maxArea", "height", "int", (
        ("公开示例", 8, [2, 4, 3, 5]),
        ("只有两条线", 3, [8, 3]),
        ("全为零", 0, [0, 0, 0]),
        ("较远的等高线", 15, [5, 1, 1, 5]),
        ("最优解在内部", 12, [1, 6, 3, 8, 1]),
    )),
    42: Suite("trapping-rain-water", "trap", "height", "int", (
        ("公开示例", 5, [4, 1, 2, 4]),
        ("单柱", 0, [4]),
        ("单调高度", 0, [1, 2, 3, 4]),
        ("较短边界", 2, [5, 0, 2]),
        ("多个洼地", 9, [4, 2, 0, 3, 2, 5]),
    )),
    20: Suite("valid-parentheses", "isValid", "s", "bool", (
        ("公开示例", True, "{[()]}"),
        ("右括号开头", False, ")("),
        ("交叉闭合", False, "([)]"),
        ("有剩余左括号", False, "(()"),
        ("并列和嵌套", True, "()[]{()}"),
    )),
    704: Suite("binary-search", "search", "nums target", "int", (
        ("公开示例", 2, [-8, -1, 4, 10], 4),
        ("单元素命中", 0, [7], 7),
        ("在两数之间", -1, [1, 5], 3),
        ("左端点", 0, [-4, 0, 2, 9, 11], -4),
        ("右端点", 3, [0, 1, 5, 9], 9),
    )),
    739: Suite("daily-temperatures", "dailyTemperatures", "temperatures", "integers", (
        ("公开示例", [1, 2, 1, 0], [61, 62, 60, 65]),
        ("单日", [0], [78]),
        ("连续同温", [0, 0, 0], [55, 55, 55]),
        ("更高而非相等", [3, 2, 1, 0], [70, 70, 64, 72]),
        ("多次升降", [1, 0, 2, 1, 0], [71, 75, 69, 60, 72]),
    )),
    150: Suite("evaluate-reverse-polish-notation", "evalRPN", "tokens", "int", (
        ("公开示例", 15, ["7", "2", "-", "3", "*"]),
        ("单个负数", -11, ["-11"]),
        ("负数向零截断", -2, ["-7", "3", "/"]),
        ("减法操作数顺序", -3, ["2", "5", "-"]),
        ("嵌套求值", 7, ["4", "9", "3", "/", "+"]),
    )),
    206: Suite("reverse-linked-list", "reverseList", "head", "linked", (
        ("公开示例", [9, 3, 8], [8, 3, 9]),
        ("空链表", [], []),
        ("单节点", [9], [9]),
        ("双节点", [-1, 0], [0, -1]),
        ("重复值", [4, 1, 2, 1], [1, 2, 1, 4]),
    )),
    21: Suite("merge-two-sorted-lists", "mergeTwoLists", "list1 list2", "linked", (
        ("公开示例", [0, 2, 3, 5], [0, 5], [2, 3]),
        ("都为空", [], [], []),
        ("左侧为空", [-1, 0], [], [-1, 0]),
        ("右侧为空", [2], [2], []),
        ("相等值与尾段", [1, 1, 2, 3, 3, 4], [1, 3], [1, 2, 3, 4]),
    )),
    141: Suite("linked-list-cycle", "hasCycle", "head pos", "bool", (
        ("公开示例", True, [7, 2, 6], 1),
        ("空链表", False, [], -1),
        ("节点指向自己", True, [1], 0),
        ("相同值不代表同一节点", False, [2, 2, 2], -1),
        ("尾部回到头节点", True, [1, 2, 3, 4], 0),
    )),
    19: Suite("remove-nth-node-from-end-of-list", "removeNthFromEnd", "head n", "linked", (
        ("公开示例", [6, 9, 4], [6, 1, 9, 4], 3),
        ("只有一个节点", [], [7], 1),
        ("删除头节点", [2, 3], [1, 2, 3], 3),
        ("删除尾节点", [8, 8], [8, 8, 9], 1),
        ("删除中间节点", [5, 6, 8], [5, 6, 7, 8], 2),
    )),
    104: Suite("maximum-depth-of-binary-tree", "maxDepth", "root", "int", (
        ("公开示例", 3, [5, 2, 8, None, None, 7]),
        ("空树", 0, []),
        ("叶节点", 1, [5]),
        ("向右偏斜", 4, [1, None, 2, None, 3, None, 4]),
        ("最长路径在左侧", 3, [7, 6, 10, 5]),
    )),
    226: Suite("invert-binary-tree", "invertTree", "root", "tree", (
        ("公开示例", [9, 12, 4, None, None, 6, 2], [9, 4, 12, 2, 6]),
        ("空树", [], []),
        ("叶节点", [1], [1]),
        ("只有右子树", [2, 4, None, 6], [2, None, 4, None, 6]),
        ("左右都有缺口", [1, 3, 2, None, 5, 4], [1, 2, 3, None, 4, 5]),
    )),
    102: Suite("binary-tree-level-order-traversal", "levelOrder", "root", "levels", (
        ("公开示例", [[8], [3, 10], [1]], [8, 3, 10, 1]),
        ("空树", [], []),
        ("叶节点", [[0]], [0]),
        ("不齐全的层", [[1], [2, 3], [4, 5]], [1, 2, 3, None, 4, 5]),
        ("重复值", [[3], [3], [3]], [3, None, 3, 3]),
    )),
    98: Suite("validate-binary-search-tree", "isValidBST", "root", "bool", (
        ("公开示例", True, [8, 3, 10, 1, 6]),
        ("空树", True, []),
        ("重复键", False, [2, 2, 3]),
        ("违反祖先范围", False, [5, 1, 8, None, None, 4, 9]),
        ("跨越零", True, [0, -3, 8, -5, -1]),
    )),
    200: Suite("number-of-islands", "numIslands", "grid", "int", (
        ("公开示例", 2, [list("101"), list("100")]),
        ("单格水域", 0, [["0"]]),
        ("仅对角相连", 2, [list("10"), list("01")]),
        ("环形陆地", 1, [list("111"), list("101"), list("111")]),
        ("单行分隔", 3, [list("1101011")]),
    )),
    78: Suite("subsets", "subsets", "nums", "subsets", (
        ("公开示例", [[], [4], [7], [4, 7]], [4, 7]),
        ("单元素", [[], [0]], [0]),
        ("负数", [[], [-1], [2], [-1, 2]], [2, -1]),
        ("不可遗漏空集", [[], [3], [4], [5], [3, 4], [4, 5], [3, 5], [3, 4, 5]], [3, 4, 5]),
        ("不依赖输入顺序", [[], [0], [2], [0, 2]], [2, 0]),
    )),
    46: Suite("permutations", "permute", "nums", "permutations", (
        ("公开示例", [[4, 9], [9, 4]], [4, 9]),
        ("单元素", [[1]], [1]),
        ("含负数", [[-2, 0], [0, -2]], [0, -2]),
        ("每个排列各一次", [[1, 2, 3], [1, 3, 2], [2, 1, 3], [2, 3, 1], [3, 1, 2], [3, 2, 1]], [3, 1, 2]),
        ("不改变元素", [[5, 6], [6, 5]], [6, 5]),
    )),
    994: Suite("rotting-oranges", "orangesRotting", "grid", "int", (
        ("公开示例", 3, [[2, 1, 1], [0, 0, 1]]),
        ("没有新鲜橘子", 0, [[0, 2]]),
        ("没有初始源", -1, [[1]]),
        ("被空格隔开", -1, [[2, 1, 0, 1]]),
        ("同时传播", 2, [[2, 1, 1, 1, 2]]),
    )),
    53: Suite("maximum-subarray", "maxSubArray", "nums", "int", (
        ("公开示例", 7, [-4, 6, -2, 3, -8]),
        ("全负数", -2, [-8, -2, -4]),
        ("单元素", 0, [0]),
        ("最优区间跨过负数", 8, [4, -1, 5, -9]),
        ("最优区间在末尾", 5, [-8, 1, -3, 2, 3]),
    )),
    55: Suite("jump-game", "canJump", "nums", "bool", (
        ("公开示例", True, [2, 0, 1, 0]),
        ("起点就是终点", True, [0]),
        ("起点无法前进", False, [0, 1]),
        ("越过中间零", True, [2, 0, 0]),
        ("零阻断路径", False, [3, 2, 1, 0, 4]),
    )),
    45: Suite("jump-game-ii", "jump", "nums", "int", (
        ("公开示例", 2, [3, 1, 1, 1, 1]),
        ("单元素", 0, [0]),
        ("无需中转", 1, [4, 0, 0, 0]),
        ("每步只能走一格", 3, [1, 1, 1, 0]),
        ("中转点选择", 2, [2, 3, 0, 1, 4]),
    )),
    56: Suite("merge-intervals", "merge", "intervals", "intervals", (
        ("公开示例", [[2, 9], [12, 14]], [[2, 5], [4, 9], [12, 14]]),
        ("单点区间", [[1, 1]], [[1, 1]]),
        ("相接也要合并", [[0, 4]], [[0, 2], [2, 4]]),
        ("乱序与嵌套", [[1, 7], [9, 10]], [[9, 10], [2, 3], [1, 7]]),
        ("连续重叠", [[1, 8]], [[1, 3], [6, 8], [2, 6], [3, 4]]),
    )),
    70: Suite("climbing-stairs", "climbStairs", "n", "int", (
        ("公开示例", 5, 4),
        ("一步", 1, 1),
        ("两步", 2, 2),
        ("顺序不同", 3, 3),
        ("更大的台阶数", 89, 10),
    )),
    198: Suite("house-robber", "rob", "nums", "int", (
        ("公开示例", 11, [4, 1, 2, 7, 3]),
        ("只有一家", 7, [7]),
        ("全为零", 0, [0, 0, 0]),
        ("隔一间选择", 12, [2, 7, 9, 3, 1]),
        ("首尾可以同时选择", 4, [2, 1, 1, 2]),
    )),
    322: Suite("coin-change", "coinChange", "coins amount", "int", (
        ("公开示例", 4, [2, 5], 11),
        ("金额为零", 0, [3], 0),
        ("无法凑出", -1, [2, 4], 7),
        ("最大面额未必最优", 2, [1, 3, 4], 6),
        ("重复使用硬币", 3, [2, 5], 15),
    )),
    1143: Suite("longest-common-subsequence", "longestCommonSubsequence", "text1 text2", "int", (
        ("公开示例", 3, "abxc", "aybc"),
        ("没有公共字符", 0, "abc", "def"),
        ("完全相同", 3, "abc", "abc"),
        ("重复字符", 2, "aaaa", "aa"),
        ("顺序受限", 2, "bac", "abc"),
    )),
}
