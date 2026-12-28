//! Random program output must never crash the terminal or produce history that
//! cannot be saved and restored. Fixed seeds run by default; set
//! RUWAC_RANDOM_SECONDS and RUWAC_RANDOM_SEED to search further.
use ruwac_term::Terminal;
use std::time::{Duration, Instant};

struct Random(u64);

impl Random {
    fn next(&mut self) -> u64 {
        self.0 ^= self.0 << 13;
        self.0 ^= self.0 >> 7;
        self.0 ^= self.0 << 17;
        self.0
    }
    fn below(&mut self, limit: u64) -> u64 {
        self.next() % limit
    }
    fn pick(&mut self, items: &[&str]) -> Vec<u8> {
        items[self.below(items.len() as u64) as usize].into()
    }
}

fn control_sequence(random: &mut Random) -> Vec<u8> {
    let mut output = b"\x1b[".to_vec();
    if random.below(4) == 0 {
        output.push(b'?');
    }
    for index in 0..random.below(4) {
        if index > 0 {
            output.push(b';');
        }
        let value = match random.below(5) {
            0 => 0,
            1 => 65_535,
            2 => random.below(300),
            3 => random.below(3_000),
            _ => random.below(10),
        };
        output.extend(value.to_string().bytes());
    }
    output.push(b'@' + random.below(63) as u8);
    output
}

fn output(random: &mut Random) -> Vec<u8> {
    let mut output = Vec::new();
    for _ in 0..1 + random.below(40) {
        output.extend(match random.below(12) {
            0 => control_sequence(random),
            1 => vec![0x1b, b' ' + random.below(94) as u8],
            2 => "界e\u{301}👩‍👩‍👧ž\u{fe0f}\u{200d}".into(),
            3 => b"\r\n".to_vec(),
            4 => random.pick(&[
                "\x1b[?1049h",
                "\x1b[?1049l",
                "\x1b[?47h",
                "\x1b[?47l",
                "\x1bc",
                "\x1b[!p",
                "\x1b[?6h",
                "\x1b[?7l",
                "\x1b[4h",
                "\x1b[?3h",
            ]),
            5 => (0..random.below(30)).map(|_| random.next() as u8).collect(),
            6 => random.pick(&[
                "\x1b]52;p;aGk=\x07",
                "\x1b]52;c;?\x07",
                "\x1b]8;;http://a/\x1b\\x\x1b]8;;\x07",
                "\x1b]0;t\x07",
            ]),
            7 => vec![b'x'; random.below(200) as usize],
            8 => b"\t".to_vec(),
            9 => b"\x08".to_vec(),
            _ => b"plain text ".to_vec(),
        });
    }
    output
}

fn check(seed: u64) {
    let mut random = Random(seed.wrapping_mul(0x9E37_79B9_7F4A_7C15) | 1);
    let mut terminal = Terminal::new(4 + random.below(40) as u16, 10 + random.below(120) as u16);
    for _ in 0..30 {
        terminal.feed(&output(&mut random));
        match random.below(8) {
            0 => {
                terminal.resize(4 + random.below(60) as u16, 10 + random.below(200) as u16);
            }
            1 => {
                terminal.snapshot();
            }
            2 => {
                terminal.capture(50);
            }
            3 => {
                terminal.history_page(random.below(50) as usize, 20);
            }
            _ => {}
        }
    }
    let archive = terminal.checkpoint_archive();
    archive.validate().expect("saved history must be valid");
    assert!(
        Terminal::restore(archive).is_ok(),
        "saved history must be restorable"
    );
}

fn setting(name: &str) -> Option<u64> {
    let value = std::env::var(name).ok()?;
    Some(value.parse().expect("a whole number"))
}

#[test]
fn random_output_never_crashes_or_prevents_saving() {
    let first = setting("RUWAC_RANDOM_SEED").unwrap_or(1);
    let search = setting("RUWAC_RANDOM_SECONDS").map(Duration::from_secs);
    let start = Instant::now();
    let mut seeds = 0;
    while search.map_or(seeds < 300, |limit| start.elapsed() < limit) {
        let seed = first.wrapping_add(seeds);
        if let Err(failure) = std::panic::catch_unwind(|| check(seed)) {
            eprintln!("Repeat this case with RUWAC_RANDOM_SEED={seed}");
            std::panic::resume_unwind(failure);
        }
        seeds += 1;
    }
    println!("{seeds} random sequences passed from seed {first}");
}
