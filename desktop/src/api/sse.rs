//! Incremental Server-Sent Events parser for the `/api/ask` stream.
//!
//! The parser is byte-oriented and chunk-boundary safe: callers feed raw
//! network chunks with [`SseParser::push`] and receive every event that
//! became complete, then call [`SseParser::finish`] at end of stream.
//!
//! Supported grammar (WHATWG EventSource, text/event-stream):
//! - line endings `\r\n`, `\n` and lone `\r` (even when split across chunks);
//! - `data:` lines collected and joined with `\n`, the single leading space
//!   after `:` stripped, non-`data` fields (`event`, `id`, `retry`) honoured;
//! - comment lines starting with `:` ignored;
//! - an empty line dispatches the pending event;
//! - unknown fields ignored;
//! - a UTF-8 BOM at the very start of the stream stripped.
//!
//! UTF-8 is decoded per completed line, so a multi-byte character split
//! across two network chunks is reassembled before decoding. Invalid UTF-8 is
//! replaced (lossy) rather than aborting the stream.

/// One dispatched Server-Sent Event.
#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub struct SseEvent {
    /// Value of the `event:` field, if any.
    pub event: Option<String>,
    /// `data:` lines joined with `\n`.
    pub data: String,
    /// Last `id:` value seen on the stream, if any.
    pub id: Option<String>,
    /// Last `retry:` value seen on the stream, if it was all digits.
    pub retry: Option<u64>,
}

/// Incremental SSE parser.
#[derive(Debug, Default)]
pub struct SseParser {
    line_buf: Vec<u8>,
    data_lines: Vec<String>,
    event_name: Option<String>,
    last_event_id: Option<String>,
    last_retry: Option<u64>,
    pending_cr: bool,
    first_line: bool,
}

impl SseParser {
    pub fn new() -> Self {
        Self {
            first_line: true,
            ..Self::default()
        }
    }

    /// Feed a raw byte chunk; returns every event completed by it.
    pub fn push(&mut self, chunk: &[u8]) -> Vec<SseEvent> {
        let mut out = Vec::new();
        for &byte in chunk {
            if self.pending_cr {
                self.pending_cr = false;
                if byte == b'\n' {
                    // Second half of a CRLF pair; the line was already closed.
                    continue;
                }
            }
            match byte {
                b'\r' => {
                    self.flush_line(&mut out);
                    self.pending_cr = true;
                }
                b'\n' => self.flush_line(&mut out),
                other => self.line_buf.push(other),
            }
        }
        out
    }

    /// End of stream: flush a trailing line and a trailing event that was not
    /// followed by a blank line (lenient: avoids losing the last event when a
    /// server closes the stream without a final separator).
    pub fn finish(&mut self) -> Vec<SseEvent> {
        let mut out = Vec::new();
        if !self.line_buf.is_empty() {
            self.flush_line(&mut out);
        }
        self.dispatch(&mut out);
        self.pending_cr = false;
        out
    }

    fn flush_line(&mut self, out: &mut Vec<SseEvent>) {
        if self.line_buf.is_empty() {
            // Empty line: dispatch the pending event.
            self.dispatch(out);
            self.first_line = false;
            return;
        }
        let bytes = std::mem::take(&mut self.line_buf);
        let mut line = String::from_utf8_lossy(&bytes).into_owned();
        if self.first_line {
            self.first_line = false;
            if let Some(stripped) = line.strip_prefix('\u{feff}') {
                line = stripped.to_string();
            }
        }
        self.process_line(&line, out);
    }

    fn process_line(&mut self, line: &str, out: &mut Vec<SseEvent>) {
        if line.is_empty() {
            self.dispatch(out);
            return;
        }
        if line.starts_with(':') {
            // Comment / keep-alive.
            return;
        }
        let (field, value) = match line.find(':') {
            Some(index) => {
                let value = &line[index + 1..];
                (&line[..index], value.strip_prefix(' ').unwrap_or(value))
            }
            None => (line, ""),
        };
        match field {
            "data" => self.data_lines.push(value.to_string()),
            "event" => self.event_name = Some(value.to_string()),
            "id" => {
                if !value.contains('\0') {
                    self.last_event_id = Some(value.to_string());
                }
            }
            "retry" => {
                if !value.is_empty() && value.bytes().all(|b| b.is_ascii_digit()) {
                    if let Ok(ms) = value.parse::<u64>() {
                        self.last_retry = Some(ms);
                    }
                }
            }
            _ => {}
        }
    }

    fn dispatch(&mut self, out: &mut Vec<SseEvent>) {
        let event_name = self.event_name.take();
        if self.data_lines.is_empty() {
            // Per spec an event with no data lines is not dispatched.
            return;
        }
        let data = self.data_lines.join("\n");
        self.data_lines.clear();
        out.push(SseEvent {
            event: event_name,
            data,
            id: self.last_event_id.clone(),
            retry: self.last_retry,
        });
    }
}

/// Parse a complete SSE byte buffer (convenience for tests and fixtures).
pub fn parse_all(input: &[u8]) -> Vec<SseEvent> {
    let mut parser = SseParser::new();
    let mut events = parser.push(input);
    events.extend(parser.finish());
    events
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_basic_events_separated_by_blank_lines() {
        let events = parse_all(b"data: one\n\ndata: two\n\n");
        assert_eq!(events.len(), 2);
        assert_eq!(events[0].data, "one");
        assert_eq!(events[1].data, "two");
        assert!(events[0].event.is_none());
    }

    #[test]
    fn joins_multiple_data_lines_with_newline() {
        let events = parse_all(b"data: line1\ndata: line2\ndata: line3\n\n");
        assert_eq!(events.len(), 1);
        assert_eq!(events[0].data, "line1\nline2\nline3");
    }

    #[test]
    fn strips_only_one_leading_space_after_colon() {
        let events = parse_all(b"data:no-space\ndata:  two-spaces\ndata\n\n");
        assert_eq!(events.len(), 1);
        assert_eq!(events[0].data, "no-space\n two-spaces\n");
    }

    #[test]
    fn ignores_comments_and_unknown_fields() {
        let events = parse_all(b": keep-alive\nfoo: bar\ndata: x\n: another\n\n");
        assert_eq!(events.len(), 1);
        assert_eq!(events[0].data, "x");
    }

    #[test]
    fn event_id_and_retry_fields_are_captured() {
        let events = parse_all(b"event: phase\nid: 7\nretry: 1500\ndata: a\n\ndata: b\n\n");
        assert_eq!(events.len(), 2);
        assert_eq!(events[0].event.as_deref(), Some("phase"));
        assert_eq!(events[0].id.as_deref(), Some("7"));
        assert_eq!(events[0].retry, Some(1500));
        assert_eq!(events[1].id.as_deref(), Some("7"));
        assert!(events[1].event.is_none());
    }

    #[test]
    fn invalid_retry_and_id_with_nul_are_ignored() {
        let events = parse_all(b"retry: abc\nid: a\0b\ndata: x\n\n");
        assert_eq!(events.len(), 1);
        assert_eq!(events[0].id, None);
        assert_eq!(events[0].retry, None);
    }

    #[test]
    fn dispatches_only_when_blank_line_arrives() {
        let mut parser = SseParser::new();
        assert!(parser.push(b"data: first\n").is_empty());
        assert!(parser.push(b"data: second\n").is_empty());
        let events = parser.push(b"\n");
        assert_eq!(events.len(), 1);
        assert_eq!(events[0].data, "first\nsecond");
    }

    #[test]
    fn event_without_data_is_not_dispatched() {
        let events = parse_all(b"event: ping\n\nid: 3\n\n");
        assert!(events.is_empty());
    }

    #[test]
    fn crlf_and_lone_cr_line_endings() {
        let events = parse_all(b"data: a\r\n\r\ndata: b\r\rdata: c\n\n");
        assert_eq!(events.len(), 3);
        assert_eq!(events[0].data, "a");
        assert_eq!(events[1].data, "b");
        assert_eq!(events[2].data, "c");
    }

    #[test]
    fn crlf_split_across_chunks_does_not_create_empty_line() {
        let mut parser = SseParser::new();
        assert!(parser.push(b"data: hello\r").is_empty());
        // The trailing `\n` completes CRLF; it must not be treated as a
        // second (empty) line that would dispatch early with stale data.
        assert!(parser.push(b"\n").is_empty());
        let events = parser.push(b"\r\n");
        assert_eq!(events.len(), 1);
        assert_eq!(events[0].data, "hello");
    }

    #[test]
    fn multibyte_utf8_split_across_chunks() {
        // "芯典" = E8 8A AF E5 85 B8; split inside both characters.
        let payload = "data: 芯典回答\n\n".as_bytes();
        let mut parser = SseParser::new();
        let mut events = Vec::new();
        for chunk in payload.chunks(3) {
            events.extend(parser.push(chunk));
        }
        events.extend(parser.finish());
        assert_eq!(events.len(), 1);
        assert_eq!(events[0].data, "芯典回答");
    }

    #[test]
    fn byte_by_byte_feeding_matches_whole_buffer() {
        let raw = "data: {\"type\":\"phase\",\"phase\":\"检索\"}\n\ndata: 第二行\n\n";
        let whole = parse_all(raw.as_bytes());
        let mut parser = SseParser::new();
        let mut bytewise = Vec::new();
        for byte in raw.as_bytes() {
            bytewise.extend(parser.push(std::slice::from_ref(byte)));
        }
        bytewise.extend(parser.finish());
        assert_eq!(whole, bytewise);
    }

    #[test]
    fn finish_flushes_trailing_event_without_blank_line() {
        let mut parser = SseParser::new();
        assert!(parser.push(b"data: last").is_empty());
        let events = parser.finish();
        assert_eq!(events.len(), 1);
        assert_eq!(events[0].data, "last");
        // Calling finish again must not re-emit anything.
        assert!(parser.finish().is_empty());
    }

    #[test]
    fn utf8_bom_at_stream_start_is_stripped() {
        let events = parse_all(b"\xef\xbb\xbfdata: x\n\n");
        assert_eq!(events.len(), 1);
        assert_eq!(events[0].data, "x");
    }

    #[test]
    fn invalid_utf8_is_replaced_not_fatal() {
        let events = parse_all(b"data: a\xffb\n\n");
        assert_eq!(events.len(), 1);
        assert!(events[0].data.starts_with('a'));
        assert!(events[0].data.ends_with('b'));
    }

    #[test]
    fn parses_ask_stream_payloads_from_parser_output() {
        use crate::api::models::AskStreamEvent;

        let raw = concat!(
            ": keep-alive\n\n",
            "data: {\"turn_id\":\"t1\",\"seq\":1,\"type\":\"phase\",\"phase\":\"retrieve\",\"detail\":\"检索\"}\n\n",
            "data: {\"turn_id\":\"t1\",\"seq\":2,\"type\":\"phase\",\"phase\":\"generate\",\"detail\":\"生成\"}\n\n",
            "data: {\"turn_id\":\"t1\",\"seq\":3,\"type\":\"result\",\"result\":{\"state\":\"answered\",\"answer\":\"答\"}}\n\n",
        );
        let events = parse_all(raw.as_bytes());
        assert_eq!(events.len(), 3);
        let parsed: Vec<AskStreamEvent> = events
            .iter()
            .map(|ev| AskStreamEvent::parse(&ev.data).unwrap())
            .collect();
        assert_eq!(parsed[0].seq(), 1);
        assert_eq!(parsed[2].seq(), 3);
        assert!(parsed[2].is_terminal());
        assert_eq!(parsed[2].turn_id(), "t1");
    }
}
