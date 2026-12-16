// A second Rust control without the standard runtime or argument conversion.
#![no_std]
#![no_main]

use core::ffi::{c_char, c_int};
use core::panic::PanicInfo;

#[link(name = "c")]
extern "C" {
    fn execv(path: *const c_char, args: *const *const c_char) -> c_int;
    fn _exit(status: c_int) -> !;
}

#[panic_handler]
fn panic(_: &PanicInfo) -> ! { unsafe { _exit(1) } }

#[no_mangle]
pub unsafe extern "C" fn main(argc: c_int, argv: *const *const c_char) -> c_int {
    if argc > 1 {
        let tail = argv.add(1);
        execv(*tail, tail);
    }
    1
}
