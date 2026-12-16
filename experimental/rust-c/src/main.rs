//! Research compiler for a subset of C17. No system compiler or assembler calls.
mod arm64;
mod elf;
mod front;

use std::env;
use std::fs::{self, File};
use std::io::{Read, Write};
use std::path::Path;

fn compile(args: &[std::ffi::OsString]) -> Result<(), String> {
    if args.len() != 5 || args[1] != "-c" || args[3] != "-o" {
        return Err("usage: igcc-rs -c file.c -o file.o".into());
    }
    let input = Path::new(&args[2]);
    let output = Path::new(&args[4]);
    if input.extension().is_none_or(|e| e != "c") ||
       output.extension().is_none_or(|e| e != "o") {
        return Err("expected a .c input and .o output".into());
    }
    let mut source = String::new();
    const LIMIT: u64 = 8 * 1024 * 1024;
    File::open(input).map_err(|e| e.to_string())?.take(LIMIT + 1)
        .read_to_string(&mut source).map_err(|e| e.to_string())?;
    if source.len() as u64 > LIMIT { return Err("input exceeds 8 MiB".into()); }
    let functions = front::parse(&source)?;
    let data = elf::object(&functions)?;
    if let Ok(m) = output.symlink_metadata() {
        if !m.file_type().is_file() { return Err("output must be a regular file".into()); }
    }
    let tmp = output.with_file_name(format!(".igcc-rs-{}.tmp", std::process::id()));
    let mut file = File::create_new(&tmp).map_err(|e| e.to_string())?;
    if let Err(e) = file.write_all(&data).and_then(|_| fs::rename(&tmp, output)) {
        let _ = fs::remove_file(tmp);
        return Err(e.to_string());
    }
    Ok(())
}

fn main() {
    if let Err(e) = compile(&env::args_os().collect::<Vec<_>>()) {
        eprintln!("igcc-rs: {e}");
        std::process::exit(1);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn checked_opcodes() {
        let f = front::parse("int add(int a, int b){return a+b;}").unwrap();
        assert_eq!(arm64::emit(&f[0].body).unwrap(),
                   [0x00,0x00,0x01,0x0b, 0xc0,0x03,0x5f,0xd6]);
        let f = front::parse("unsigned f(unsigned x){return x;}").unwrap();
        assert_eq!(arm64::emit(&f[0].body).unwrap(), [0xc0,0x03,0x5f,0xd6]);
    }

    #[test]
    fn invalid_inputs() {
        for bad in ["", "int f(int x){return x++;}", "int f(int x){return y;}",
                    "int f(int a,int a){return a;}", "int f(){return 0;} int f(){return 1;}",
                    "int f(){return 4294967296u;}", "int f(){return 08;}", "/*",
                    "int f(){return 0;} #include <a>", "int f(int x){return x&&1;}",
                    "int f(){return 1;}// line splice\\\nint g(){return 2;}"] {
            assert!(front::parse(bad).is_err(), "accepted {bad}");
        }
    }

    #[test]
    fn depth_limit() {
        let input = format!("int f(void){{return {}1{};}}", "(".repeat(1000), ")".repeat(1000));
        assert!(front::parse(&input).is_err());
    }

    #[test]
    fn stable_object() {
        let code = "/* x */ int f(void){return 0xABCD0191u;} // y\nint g(int n){return n-7;}";
        let first = elf::object(&front::parse(code).unwrap()).unwrap();
        assert_eq!(&first[..7], b"\x7fELF\x02\x01\x01");
        assert_eq!(first, elf::object(&front::parse(code).unwrap()).unwrap());
    }
}
