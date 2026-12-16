//! A deliberately narrow C17 grammar. Reject other constructs before writing an object.
use std::collections::HashSet;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Ty { Int, Uint }

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Op {
    Add, Sub, Mul, Div, Mod, And, Or, Xor, Shl, Shr,
    Lt, Le, Gt, Ge, Eq, Ne, Neg, Not, Invert,
}

#[derive(Debug)]
pub enum Expr {
    Arg(u8), Const(u32),
    Unary(Op, Box<Expr>),
    // The type selects signed or unsigned instruction variants.
    Binary(Op, Ty, Box<Expr>, Box<Expr>),
}

#[derive(Debug)]
pub struct Function<'a> {
    pub name: &'a str,
    pub body: Expr,
}

type Result<T> = std::result::Result<T, String>;

fn ident(s: &str) -> bool {
    let keywords = [
        "auto", "break", "case", "char", "const", "continue", "default", "do", "double",
        "else", "enum", "extern", "float", "for", "goto", "if", "inline", "int", "long",
        "register", "restrict", "return", "short", "signed", "sizeof", "static", "struct",
        "switch", "typedef", "union", "unsigned", "void", "volatile", "while", "asm",
        "typeof", "linux", "unix", "bool", "true", "false", "nullptr", "alignas",
        "alignof", "constexpr", "static_assert", "thread_local",
    ];
    // No reserved identifiers or implementation-defined predefined macros.
    !s.is_empty() && s.as_bytes()[0].is_ascii_alphabetic() &&
        s.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'_') && !keywords.contains(&s)
}

fn lex(mut s: &str) -> Result<Vec<&str>> {
    if !s.is_ascii() || s.contains('\\') || s.contains("??") || s.contains('\0') {
        return Err("unsupported input encoding, trigraph or line splice".into());
    }
    let mut result = Vec::new();
    while !s.is_empty() {
        if s.starts_with("//") {
            s = s.trim_start_matches(|c| c != '\n' && c != '\r');
            continue;
        }
        if let Some(rest) = s.strip_prefix("/*") {
            let end = rest.find("*/").ok_or("unterminated block comment")?;
            s = &rest[end + 2..];
            continue;
        }
        let first = s.as_bytes()[0];
        if first.is_ascii_whitespace() || first == 11 {
            s = &s[1..];
            continue;
        }
        let n = if first.is_ascii_alphanumeric() || first == b'_' {
            s.bytes().take_while(|b| b.is_ascii_alphanumeric() || *b == b'_').count()
        } else if s.len() >= 2 && matches!(&s[..2], "++" | "--" | "&&" | "||" | "<<" |
                ">>" | "<=" | ">=" | "==" | "!=" | "->" | "<:" | ":>" | "<%" | "%>" | "%:") {
            2
        } else if b"(){},;+-*/%~!^|&<>".contains(&first) {
            1
        } else {
            return Err(format!("unsupported byte {first:#x} near token {}", result.len()));
        };
        result.push(&s[..n]);
        s = &s[n..];
        if result.len() > 2_000_000 {
            return Err("token budget exceeded".into());
        }
    }
    Ok(result)
}

fn number(token: &str) -> Result<(Ty, Expr)> {
    let raw = token.trim_end_matches(['u','U']);
    if token.len() - raw.len() > 1 { return Err("invalid integer suffix".into()); }
    let unsigned = raw != token;
    let hex = raw.starts_with("0x") || raw.starts_with("0X");
    let n = if hex {
        u32::from_str_radix(&raw[2..], 16)
    } else if raw.len() > 1 && raw.starts_with('0') {
        return Err("octal literals are unsupported".into());
    } else {
        raw.parse::<u32>()
    }.map_err(|_| format!("unsupported integer {token}"))?;
    if n > i32::MAX as u32 && !hex && !unsigned {
        return Err("long integers are unsupported".into());
    }
    let ty = if unsigned || n > i32::MAX as u32 { Ty::Uint } else { Ty::Int };
    Ok((ty, Expr::Const(n)))
}

struct Parser<'a> {
    toks: Vec<&'a str>,
    at: usize,
    args: Vec<(&'a str, Ty)>,
    nodes: usize,
}

impl<'a> Parser<'a> {
    fn peek(&self) -> &'a str { self.toks.get(self.at).copied().unwrap_or("") }
    fn eat(&mut self, item: &str) -> bool {
        if self.peek() == item { self.at += 1; true } else { false }
    }
    fn need(&mut self, item: &str) -> Result<()> {
        if self.eat(item) { Ok(()) } else {
            Err(format!("expected {item:?}, got {:?} at token {}", self.peek(), self.at))
        }
    }
    fn ty(&mut self) -> Result<Ty> {
        if self.eat("unsigned") {
            self.eat("int");
            Ok(Ty::Uint)
        } else if self.eat("signed") {
            self.eat("int");
            Ok(Ty::Int)
        } else {
            self.need("int")?;
            Ok(Ty::Int)
        }
    }
    fn name(&mut self) -> Result<&'a str> {
        let token = self.peek();
        if !ident(token) { return Err(format!("invalid or reserved identifier {token:?}")); }
        self.at += 1;
        Ok(token)
    }
    fn expr(&mut self, min: u8, depth: u16) -> Result<(Ty, Expr)> {
        use Op::*;
        self.nodes += 1;
        if self.nodes > 256 || depth > 64 { return Err("expression too complex".into()); }
        let s = self.peek();
        let (mut ty, mut lhs) = if self.eat("(") {
            let x = self.expr(1, depth + 1)?;
            self.need(")")?;
            x
        } else if matches!(s, "-" | "+" | "~" | "!") {
            self.at += 1;
            let (t, e) = self.expr(9, depth + 1)?;
            match s {
                "-" => (t, Expr::Unary(Neg, Box::new(e))),
                "!" => (Ty::Int, Expr::Unary(Not, Box::new(e))),
                "~" => (t, Expr::Unary(Invert, Box::new(e))),
                _ => (t, e),
            }
        } else if s.as_bytes().first().is_some_and(u8::is_ascii_digit) {
            self.at += 1;
            number(s)?
        } else {
            let arg = self.name()?;
            let i = self.args.iter().position(|p| p.0 == arg)
                .ok_or_else(|| format!("unknown variable {arg}"))?;
            (self.args[i].1, Expr::Arg(i as u8))
        };
        loop {
            let (op, prec) = match self.peek() {
                "|" => (Or,1), "^" => (Xor,2), "&" => (And,3),
                "==" => (Eq,4), "!=" => (Ne,4),
                "<" => (Lt,5), "<=" => (Le,5), ">" => (Gt,5), ">=" => (Ge,5),
                "<<" => (Shl,6), ">>" => (Shr,6), "+" => (Add,7), "-" => (Sub,7),
                "*" => (Mul,8), "/" => (Div,8), "%" => (Mod,8),
                _ => break,
            };
            if prec < min { break; }
            self.at += 1;
            let (rt, rhs) = self.expr(prec+1, depth+1)?;
            let common = if matches!(op, Shl | Shr) || ty == rt { ty } else { Ty::Uint };
            ty = if matches!(op, Eq | Ne | Lt | Le | Gt | Ge) { Ty::Int } else { common };
            lhs = Expr::Binary(op, common, Box::new(lhs), Box::new(rhs));
        }
        Ok((ty, lhs))
    }
    fn function(&mut self) -> Result<Function<'a>> {
        // Both accepted return types use the low 32 bits of x0.
        self.ty()?;
        let name = self.name()?;
        self.need("(")?;
        self.args.clear();
        if !self.eat("void") && self.peek() != ")" {
            loop {
                if self.args.len() >= 8 { return Err("too many parameters".into()); }
                let ty = self.ty()?;
                let arg = self.name()?;
                if self.args.iter().any(|p| p.0 == arg) { return Err("duplicate parameter".into()); }
                self.args.push((arg,ty));
                if !self.eat(",") { break; }
            }
        }
        self.need(")")?;
        self.need("{")?;
        self.need("return")?;
        self.nodes = 0;
        let (_, body) = self.expr(1,0)?;
        self.need(";")?;
        self.need("}")?;
        Ok(Function { name, body })
    }
}

pub fn parse(source: &str) -> Result<Vec<Function<'_>>> {
    let mut parser = Parser { toks: lex(source)?, at: 0, args: Vec::new(), nodes: 0 };
    let mut result = Vec::new();
    let mut names = HashSet::new();
    while parser.peek() != "" {
        let f = parser.function()?;
        if !names.insert(f.name) { return Err(format!("duplicate function {}", f.name)); }
        result.push(f);
    }
    if result.is_empty() { return Err("expected at least one function".into()); }
    Ok(result)
}
