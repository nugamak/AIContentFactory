//! WASI harness for an unmodified AutoSubs VAD snapping module.
#![allow(dead_code)]

mod types {
    pub struct WordTimestamp {
        pub text: String,
        pub start: f64,
        pub end: f64,
        pub probability: Option<f64>,
    }

    pub struct Segment {
        pub text: String,
        pub start: f64,
        pub end: f64,
        pub words: Option<Vec<WordTimestamp>>,
        pub speaker_id: Option<String>,
    }

    pub struct SpeechSegment {
        pub start: f64,
        pub end: f64,
        pub samples: Vec<f32>,
        pub speaker_id: Option<String>,
    }
}

#[path = "autosubs-vad_snap.rs"]
mod vad_snap;

use std::io::{self, BufRead};
use types::{Segment, WordTimestamp};

fn main() {
    let mut speech = Vec::new();
    let mut segments = Vec::<Segment>::new();
    for row in io::stdin().lock().lines().map(Result::unwrap) {
        let fields: Vec<_> = row.split_ascii_whitespace().collect();
        let [kind, start_us, end_us] = fields.as_slice() else {
            panic!("Expected timestamps and a row type");
        };
        let start = start_us.parse::<f64>().unwrap() / 1_000_000.0;
        let end = end_us.parse::<f64>().unwrap() / 1_000_000.0;
        match *kind {
            "V" => speech.push((start, end)),
            "S" => segments.push(Segment {
                text: String::new(),
                start,
                end,
                words: Some(Vec::new()),
                speaker_id: None,
            }),
            "W" => segments.last_mut().unwrap().words.as_mut().unwrap().push(WordTimestamp {
                text: String::new(),
                start,
                end,
                probability: None,
            }),
            _ => panic!("Unknown row type"),
        }
    }
    vad_snap::snap_timestamps_to_vad(&mut segments, &speech, &vad_snap::VadSnapConfig::default());
    for segment in segments {
        println!("S\t{:.0}\t{:.0}", segment.start * 1_000_000.0, segment.end * 1_000_000.0);
        for word in segment.words.unwrap() {
            println!("W\t{:.0}\t{:.0}", word.start * 1_000_000.0, word.end * 1_000_000.0);
        }
    }
}
