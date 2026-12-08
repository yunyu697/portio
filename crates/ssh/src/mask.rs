//! 文件栏掩码：按 WinSCP 的口径决定「哪些名字看得见」。
//!
//! 语法对齐 <https://winscp.net/eng/docs/file_mask>：
//! `*` 任意个字符、`?` 恰好一个、`[abc]` 集合、`[a-z]` 区间；`;` 或 `,` 分隔多组；
//! `|` 前为包含、后为排除（包含为空=全包含，排除为空=不排除）；分隔符连写表示字面字符。
//!
//! 这一层只认名字，不管它是文件还是目录——面板上的掩码对两者一视同仁，
//! 隐藏 `node_modules` 这类目录本来就是最常见用法。

/// 一条掩码：包含组 + 排除组。两组都空 = 全放过。
#[derive(Debug, Clone, Default)]
pub struct Mask {
    include: Vec<Pattern>,
    exclude: Vec<Pattern>,
}

#[derive(Debug, Clone)]
struct Pattern {
    segs: Vec<Seg>,
}

#[derive(Debug, Clone)]
enum Seg {
    Lit(char),
    Any,
    One,
    Set(Vec<(char, char)>),
}

impl Mask {
    /// 解析掩码串。非法写法一律当字面量，不抛错——用户输错了应该看到"筛不掉东西"，
    /// 而不是一个弹窗把面板拦住。
    pub fn parse(spec: &str) -> Self {
        let (inc, exc) = split_pipe(spec);
        Mask {
            include: inc.iter().map(|s| Pattern::parse(s)).collect(),
            exclude: exc.iter().map(|s| Pattern::parse(s)).collect(),
        }
    }

    /// 没有任何有效条目（只输空白或只输分隔符）视为「不筛」。
    pub fn is_empty(&self) -> bool {
        self.include.is_empty() && self.exclude.is_empty()
    }

    pub fn matches(&self, name: &str) -> bool {
        if self.is_empty() {
            return true;
        }
        let lower = name.to_lowercase();
        let included = self.include.is_empty() || self.include.iter().any(|p| p.matches(&lower));
        if !included {
            return false;
        }
        !self.exclude.iter().any(|p| p.matches(&lower))
    }
}

/// 按首个未转义的 `|` 切包含 / 排除。`||` 是字面的 `|`。
fn split_pipe(spec: &str) -> (Vec<String>, Vec<String>) {
    let chars: Vec<char> = spec.chars().collect();
    let mut inc_raw = String::new();
    let mut exc_raw = String::new();
    let mut i = 0;
    let mut in_exc = false;
    while i < chars.len() {
        let c = chars[i];
        if c == '|' {
            if chars.get(i + 1) == Some(&'|') {
                // 连写 = 字面竖线，留在当前那一半里
                if in_exc {
                    exc_raw.push('|')
                } else {
                    inc_raw.push('|')
                }
                i += 2;
                continue;
            }
            in_exc = true;
            i += 1;
            continue;
        }
        if in_exc {
            exc_raw.push(c)
        } else {
            inc_raw.push(c)
        }
        i += 1;
    }
    (split_list(&inc_raw), split_list(&exc_raw))
}

/// 按 `;` 或 `,` 切多条；同一个分隔符连写两次表示字面字符。
fn split_list(raw: &str) -> Vec<String> {
    let chars: Vec<char> = raw.chars().collect();
    let mut out = Vec::new();
    let mut cur = String::new();
    let mut i = 0;
    while i < chars.len() {
        let c = chars[i];
        if (c == ';' || c == ',') && chars.get(i + 1) == Some(&c) {
            cur.push(c);
            i += 2;
            continue;
        }
        if c == ';' || c == ',' {
            out.push(cur.clone());
            cur.clear();
            i += 1;
            continue;
        }
        cur.push(c);
        i += 1;
    }
    out.push(cur);
    out.into_iter().filter(|s| !s.trim().is_empty()).collect()
}

impl Pattern {
    fn parse(pat: &str) -> Self {
        let chars: Vec<char> = pat.trim().chars().collect();
        let mut segs = Vec::new();
        let mut i = 0;
        while i < chars.len() {
            match chars[i] {
                '*' => {
                    if !matches!(segs.last(), Some(Seg::Any)) {
                        segs.push(Seg::Any);
                    }
                    i += 1;
                }
                '?' => {
                    segs.push(Seg::One);
                    i += 1;
                }
                '[' => {
                    // 找收尾的 ']'；找不到就是字面 '['，别把整条掩码作废
                    if let Some(j) = chars[i + 1..].iter().position(|c| *c == ']') {
                        let body: String = chars[i + 1..i + 1 + j].iter().collect();
                        if let Some(set) = parse_set(&body) {
                            segs.push(Seg::Set(set));
                            i = i + j + 2;
                            continue;
                        }
                    }
                    segs.push(Seg::Lit('['));
                    i += 1;
                }
                c => {
                    for l in c.to_lowercase() {
                        segs.push(Seg::Lit(l));
                    }
                    i += 1;
                }
            }
        }
        Pattern { segs }
    }

    fn matches(&self, lower: &str) -> bool {
        let name: Vec<char> = lower.chars().collect();
        match_segs(&self.segs, &name)
    }
}

/// `[abc]` / `[a-z]`。里头的 `-` 只有写成 `x-y` 才是区间，头尾的 `-` 当字面。
fn parse_set(body: &str) -> Option<Vec<(char, char)>> {
    let chars: Vec<char> = body.to_lowercase().chars().collect();
    if chars.is_empty() {
        return None;
    }
    let mut out = Vec::new();
    let mut i = 0;
    while i < chars.len() {
        if i + 2 < chars.len() && chars[i + 1] == '-' {
            let (a, b) = (chars[i], chars[i + 2]);
            if a <= b {
                out.push((a, b));
            } else {
                // 反着的区间按字面收，不猜用户意思
                out.push((a, a));
                out.push(('-', '-'));
                out.push((b, b));
            }
            i += 3;
            continue;
        }
        out.push((chars[i], chars[i]));
        i += 1;
    }
    Some(out)
}

fn match_segs(segs: &[Seg], name: &[char]) -> bool {
    // 经典回溯：`*` 记一个可回退的位置。名字与掩码都很短，不值得上 DP。
    let (mut si, mut ni) = (0usize, 0usize);
    let mut star: Option<(usize, usize)> = None;
    while ni < name.len() {
        match segs.get(si) {
            Some(Seg::Any) => {
                star = Some((si, ni));
                si += 1;
            }
            Some(Seg::One) => {
                si += 1;
                ni += 1;
            }
            Some(Seg::Lit(c)) if *c == name[ni] => {
                si += 1;
                ni += 1;
            }
            Some(Seg::Set(set)) if set.iter().any(|(a, b)| *a <= name[ni] && name[ni] <= *b) => {
                si += 1;
                ni += 1;
            }
            _ => {
                // 对不上就退回上一个 `*`，让它多吃一个字符
                match star {
                    Some((ssi, sni)) => {
                        si = ssi + 1;
                        ni = sni + 1;
                        star = Some((ssi, sni + 1));
                    }
                    None => return false,
                }
            }
        }
    }
    while matches!(segs.get(si), Some(Seg::Any)) {
        si += 1;
    }
    si == segs.len()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn empty_or_blank_mask_lets_everything_through() {
        for spec in ["", "   ", "|"] {
            let m = Mask::parse(spec);
            assert!(m.is_empty(), "{spec:?} 不该算有效掩码");
            assert!(m.matches("anything.log"));
        }
    }

    #[test]
    fn star_and_star_dot_follow_the_literal_rule() {
        assert!(Mask::parse("*").matches("noext"));
        assert!(Mask::parse("*").matches("a.tar.gz"));
        // `*.*` 按 WinSCP 的字面规则要有个点，不是 DOS 的「全部」
        assert!(Mask::parse("*.*").matches("a.log"));
        assert!(!Mask::parse("*.*").matches("noext"));
    }

    #[test]
    fn question_mark_is_exactly_one_char() {
        let m = Mask::parse("photo????.jpg");
        assert!(m.matches("photo1234.jpg"));
        assert!(!m.matches("photo123.jpg"));
        assert!(!m.matches("photo12345.jpg"));
    }

    #[test]
    fn sets_and_ranges() {
        let m = Mask::parse("index_[abc].html");
        assert!(m.matches("index_a.html"));
        assert!(m.matches("index_c.html"));
        assert!(!m.matches("index_d.html"));

        let r = Mask::parse("index_[a-z].html");
        assert!(r.matches("index_q.html"));
        assert!(r.matches("index_A.html")); // 不区分大小写，A 落进 a-z
        assert!(!r.matches("index_1.html"));

        // 头尾的 '-' 是字面
        let lit = Mask::parse("file[-a].txt");
        assert!(lit.matches("file-.txt"));
        assert!(lit.matches("filea.txt"));
    }

    #[test]
    fn include_plus_exclude() {
        let m = Mask::parse("*.jpg; *.gif | 2010*");
        assert!(m.matches("cat.jpg"));
        assert!(m.matches("dog.gif"));
        assert!(!m.matches("2010cat.jpg"));
        assert!(!m.matches("note.txt"));
    }

    #[test]
    fn empty_include_with_pipe_means_only_exclude() {
        let m = Mask::parse("|*.bak");
        assert!(!m.matches("old.bak"));
        assert!(m.matches("old.log"));
        assert!(m.matches("noext"));
    }

    #[test]
    fn doubled_separators_are_literal() {
        let m = Mask::parse("filewith,,comma*");
        assert!(m.matches("filewith,comma1"));
        assert!(!m.matches("filewithxcomma1"));

        let p = Mask::parse("a||b*");
        assert!(p.matches("a|bx"));
        assert!(!p.matches("ax"));
    }

    #[test]
    fn matching_ignores_case_on_both_sides() {
        assert!(Mask::parse("*.LOG").matches("run.log"));
        assert!(Mask::parse("README*").matches("readme.md"));
        assert!(Mask::parse("[A-C]*").matches("bob.txt"));
    }

    #[test]
    fn unclosed_bracket_is_a_literal_not_a_dead_mask() {
        let m = Mask::parse("weird[1*");
        assert!(m.matches("weird[1abc"));
        assert!(!m.matches("weird2abc"));
    }
}
