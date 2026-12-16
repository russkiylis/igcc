// Same task as bench/dispatch.S and the C launcher, using Rust's runtime.
use std::os::unix::process::CommandExt;
use std::process::Command;

fn main() {
    let mut args = std::env::args_os().skip(1);
    if let Some(program) = args.next() {
        let _ = Command::new(program).args(args).exec();
    }
    std::process::exit(1);
}
