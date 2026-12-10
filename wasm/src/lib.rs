//! A sine oscillator for the device probe, built as plain WebAssembly.
//!
//! The interface is numbers and one array only (no helper code, no text), the form planned for
//! the real engine on the audio thread. The page hands these bytes to the AudioWorklet, which
//! instantiates them there and copies each rendered block to its output.
//!
//! The oscillator uses the two-term recurrence y[n] = 2 cos(w) y[n-1] - y[n-2], so it needs no
//! sine function: the caller passes cos(w) and sin(w) once.
#![no_std]

const BLOCK: usize = 128;

struct State {
    buf: [f32; BLOCK],
    k: f32,
    y1: f32,
    y2: f32,
}

static mut ST: State = State {
    buf: [0.0; BLOCK],
    k: 0.0,
    y1: 0.0,
    y2: 0.0,
};

fn state() -> &'static mut State {
    // One audio thread calls this module; nothing else touches the state.
    unsafe { &mut *core::ptr::addr_of_mut!(ST) }
}

/// Address of the output block (128 f32 values) in the module's memory.
#[unsafe(no_mangle)]
pub extern "C" fn buf_ptr() -> *const f32 {
    core::ptr::addr_of!(state().buf) as *const f32
}

/// Starts a sine of amplitude `amp` at phase 0, for an angular step w with c = cos(w), s = sin(w).
#[unsafe(no_mangle)]
pub extern "C" fn start(c: f32, s: f32, amp: f32) {
    let st = state();
    st.k = 2.0 * c;
    st.y1 = -amp * s; // amp * sin(-w)
    st.y2 = -2.0 * amp * s * c; // amp * sin(-2w)
}

/// Renders `n` samples (at most 128) into the output block and returns how many were written.
#[unsafe(no_mangle)]
pub extern "C" fn render(n: u32) -> u32 {
    let st = state();
    let n = (n as usize).min(BLOCK);
    for x in st.buf[..n].iter_mut() {
        let y0 = st.k * st.y1 - st.y2;
        st.y2 = st.y1;
        st.y1 = y0;
        *x = y0;
    }
    n as u32
}

#[panic_handler]
fn panic(_: &core::panic::PanicInfo) -> ! {
    loop {}
}
