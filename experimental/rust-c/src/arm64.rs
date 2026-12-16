//! Little-endian A64, AAPCS64. W0..7 hold immutable inputs until the final write to W0.
//! W8..W15 hold partial results. W16 is reserved for the quotient in remainder.
//! All functions are leaves. They preserve SP, the link register, W18 and callee saves.
use crate::front::{Expr, Op, Ty};

type Result<T> = std::result::Result<T, String>;

#[derive(Default)]
struct Encoder {
    bytes: Vec<u8>,
}

impl Encoder {
    fn word(&mut self, insn: u32) {
        self.bytes.extend_from_slice(&insn.to_le_bytes());
    }

    fn reg3(&mut self, op: u32, d: u32, n: u32, m: u32) {
        self.word(op | d | (n << 5) | (m << 16));
    }

    fn cset(&mut self, d: u32, cond: u32) {
        // CSINC Wd, WZR, WZR, inverse-condition
        self.word(0x1a9f07e0 | ((cond ^ 1) << 12) | d);
    }

    fn operand(&mut self, expr: &Expr, next: u32) -> Result<u32> {
        match expr {
            Expr::Arg(i) => Ok(*i as u32),
            Expr::Const(0) => Ok(31), // WZR for register instructions
            _ => {
                if next > 15 { return Err("register budget exceeded".into()); }
                self.expr(expr, next, next)?;
                Ok(next)
            }
        }
    }

    fn expr(&mut self, expr: &Expr, d: u32, next: u32) -> Result<()> {
        use Op::*;
        match expr {
            Expr::Arg(i) => {
                if *i as u32 != d { self.reg3(0x2a000000, d, 31, *i as u32); }
            }
            Expr::Const(n) => {
                self.word(0x52800000 | ((n & 65535) << 5) | d); // MOVZ
                if n >> 16 != 0 { self.word(0x72a00000 | ((n >> 16) << 5) | d); } // MOVK
            }
            Expr::Unary(op, arg) => {
                let a = self.operand(arg, next)?;
                match op {
                    Neg => self.reg3(0x4b000000, d, 31, a),
                    Invert => self.reg3(0x2a200000, d, 31, a),
                    Not => {
                        self.reg3(0x6b000000, 31, a, 31); // CMP a, WZR
                        self.cset(d, 0);
                    }
                    _ => unreachable!(),
                }
            }
            Expr::Binary(op, ty, lhs, rhs) => {
                let signed = *ty == Ty::Int;
                // AArch64 MADD has the same low 32 bits for signed and unsigned operands.
                // This grammar has no calls, stores, or volatile expressions.
                if !cfg!(no_fuse) && *op == Add {
                    if let Expr::Binary(Mul, _, x, y) = &**lhs {
                        let a = self.operand(x, next)?;
                        let next = next + u32::from(a == next);
                        let b = self.operand(y, next)?;
                        let c = self.operand(rhs, next + u32::from(b == next))?;
                        self.reg3(0x1b000000 | (c << 10), d, a, b);
                        return Ok(());
                    }
                }
                let l = self.operand(lhs, next)?;
                // Fold the right operand's shift into a logical or arithmetic instruction.
                if !cfg!(no_fuse) && matches!(op, Add | Sub | Xor | Or | And) {
                    if let Expr::Binary(shift @ (Shl | Shr), width, arg, count) = &**rhs {
                        if let Expr::Const(n @ 0..=31) = **count {
                            let kind = if *shift == Shl { 0 } else if *width == Ty::Uint { 1 } else { 2 };
                            let base = match op {
                                Add => 0x0b000000, Sub => 0x4b000000, Xor => 0x4a000000,
                                Or => 0x2a000000, And => 0x0a000000, _ => unreachable!(),
                            };
                            let r = self.operand(arg, next + u32::from(l == next))?;
                            self.reg3(base | (kind << 22) | (n << 10), d, l, r);
                            return Ok(());
                        }
                    }
                }
                if let Expr::Const(n) = **rhs {
                    // Register 31 denotes SP in ADD/SUB immediate, never pass WZR there.
                    if l != 31 && n < 4096 && matches!(op, Add | Sub) {
                        let base = if *op == Add { 0x11000000 } else { 0x51000000 };
                        self.word(base | (n << 10) | (l << 5) | d);
                        return Ok(());
                    }
                    if n < 32 && matches!(op, Shl | Shr) {
                        let (rot, end) = if *op == Shl { ((32 - n) & 31, 31 - n) } else { (n, 31) };
                        let base = if *op == Shr && signed { 0x13000000 } else { 0x53000000 };
                        self.word(base | (rot << 16) | (end << 10) | (l << 5) | d);
                        return Ok(());
                    }
                }
                let r = self.operand(rhs, next + u32::from(l == next))?;
                match op {
                    Add => self.reg3(0x0b000000, d, l, r),
                    Sub => self.reg3(0x4b000000, d, l, r),
                    Mul => self.reg3(0x1b007c00, d, l, r),
                    And => self.reg3(0x0a000000, d, l, r),
                    Or  => self.reg3(0x2a000000, d, l, r),
                    Xor => self.reg3(0x4a000000, d, l, r),
                    Shl => self.reg3(0x1ac02000, d, l, r),
                    Shr => self.reg3(if signed { 0x1ac02800 } else { 0x1ac02400 }, d, l, r),
                    Div | Mod => {
                        let dst = if *op == Div { d } else { 16 };
                        self.reg3(if signed { 0x1ac00c00 } else { 0x1ac00800 }, dst, l, r);
                        if *op == Mod { self.reg3(0x1b008000 | (l << 10), d, 16, r); } // MSUB
                    }
                    Eq | Ne | Lt | Le | Gt | Ge => {
                        self.reg3(0x6b000000, 31, l, r);
                        let cond = match op {
                            Eq => 0, Ne => 1, Lt => if signed {11} else {3},
                            Le => if signed {13} else {9}, Gt => if signed {12} else {8},
                            Ge => if signed {10} else {2}, _ => unreachable!(),
                        };
                        self.cset(d, cond);
                    }
                    _ => unreachable!(),
                }
            }
        }
        Ok(())
    }
}

pub fn emit(body: &Expr) -> Result<Vec<u8>> {
    let mut code = Encoder::default();
    code.expr(body, 0, 8)?;
    code.word(0xd65f03c0); // RET x30
    Ok(code.bytes)
}
