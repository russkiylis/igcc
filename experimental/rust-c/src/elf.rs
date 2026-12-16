//! Minimal ELF64 ET_REL. No relocations: leaf functions access no external symbols.
use crate::arm64;
use crate::front::Function;

fn put16(buf: &mut Vec<u8>, value: u16) { buf.extend_from_slice(&value.to_le_bytes()); }
fn put32(buf: &mut Vec<u8>, value: u32) { buf.extend_from_slice(&value.to_le_bytes()); }
fn put64(buf: &mut Vec<u8>, value: u64) { buf.extend_from_slice(&value.to_le_bytes()); }

fn symbol(buf: &mut Vec<u8>, name: u32, info: u8, offset: usize, size: usize) {
    put32(buf, name);
    buf.extend_from_slice(&[info, 0]);
    put16(buf, 1); // .text
    put64(buf, offset as u64);
    put64(buf, size as u64);
}

struct Section<'a> {
    name: &'static str,
    data: &'a [u8],
    kind: u32,
    flags: u64,
    align: usize,
}

pub fn object(functions: &[Function<'_>]) -> Result<Vec<u8>, String> {
    let mut text = Vec::new();
    let mut strings = b"\0$x\0".to_vec();
    let mut symbols = vec![0; 24];
    symbol(&mut symbols, 0, 3, 0, 0); // STB_LOCAL, STT_SECTION
    symbol(&mut symbols, 1, 0, 0, 0); // AArch64 code mapping symbol $x
    for function in functions {
        let code = arm64::emit(&function.body).map_err(|e| format!("{}: {e}", function.name))?;
        symbol(&mut symbols, strings.len() as u32, 0x12, text.len(), code.len());
        text.extend_from_slice(&code);
        strings.extend_from_slice(function.name.as_bytes());
        strings.push(0);
    }
    let mut names = Vec::from(b"\0".as_slice());
    let labels = [".text", ".symtab", ".strtab", ".note.GNU-stack", ".shstrtab"];
    for label in labels {
        names.extend_from_slice(label.as_bytes());
        names.push(0);
    }
    let sections = [
        Section { name: labels[0], data: &text, kind: 1, flags: 6, align: 4 },
        Section { name: labels[1], data: &symbols, kind: 2, flags: 0, align: 8 },
        Section { name: labels[2], data: &strings, kind: 3, flags: 0, align: 1 },
        Section { name: labels[3], data: &[], kind: 1, flags: 0, align: 1 },
        Section { name: labels[4], data: &names, kind: 3, flags: 0, align: 1 },
    ];
    let mut file = b"\x7fELF\x02\x01\x01".to_vec();
    file.resize(16, 0);
    put16(&mut file, 1);   // ET_REL
    put16(&mut file, 183); // EM_AARCH64
    put32(&mut file, 1);
    file.resize(52, 0);
    for value in [64, 0, 0, 64, 6, 5] { put16(&mut file, value); }
    let mut headers = vec![0; 64]; // Required section zero.
    let mut name = 1;
    for s in sections {
        file.resize(file.len().next_multiple_of(s.align), 0);
        put32(&mut headers, name);
        put32(&mut headers, s.kind);
        put64(&mut headers, s.flags);
        put64(&mut headers, 0);
        put64(&mut headers, file.len() as u64);
        put64(&mut headers, s.data.len() as u64);
        let symtab = s.kind == 2;
        put32(&mut headers, if symtab { 3 } else { 0 }); // link to .strtab
        put32(&mut headers, if symtab { 3 } else { 0 }); // first global
        put64(&mut headers, s.align as u64);
        put64(&mut headers, if symtab { 24 } else { 0 });
        name += s.name.len() as u32 + 1;
        file.extend_from_slice(s.data);
    }
    file.resize(file.len().next_multiple_of(8), 0);
    let shoff = file.len() as u64;
    file[40..48].copy_from_slice(&shoff.to_le_bytes());
    file.extend_from_slice(&headers);
    Ok(file)
}
