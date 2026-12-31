#!/usr/bin/env python3
"""Heuristic linter for cold outreach emails (EN + ID). Standard library only.

Usage:
  python3 cold_email_lint.py FILE [--variant standard|academic] [--json] [--final]

Checks surface signals only; it cannot verify whether a company fact or metric
is true, or whether paragraph 2 genuinely proves sentence 1. Always complete
the 5-gate human checklist alongside this script.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

BIO_FIRST_PATTERNS = [
    (r"\bmy name is\b", "writer intro ('my name is')"),
    (r"^\s*i(?:'m| am) writing to\b", "formula opener ('I am writing to')"),
    (r"\blet me introduce myself\b", "writer intro ('let me introduce myself')"),
    (r"\bi hope this (?:email|message|note) finds you well\b", "filler greeting ('hope this email finds you well')"),
    (r"\bi hope you(?:'re| are) doing well\b", "filler greeting ('hope you are doing well')"),
    (r"\bi graduated (?:from|with)\b", "bio-first degree lead ('I graduated from/with')"),
    (r"\bi(?:'m| am) a (?:recent|passionate|dedicated|motivated|results-driven|\d+[- ]year)\b", "bio-first self-description ('I am a ...')"),
    (r"\b(?:i am|i'm) \d{2} years old\b", "age in opener"),
    (r"\bperkenalkan\b", "writer intro ('perkenalkan')"),
    (r"\bnama saya\b", "writer intro ('nama saya')"),
    (r"\bsaya adalah\b", "bio-first self-description ('saya adalah')"),
    (r"\bizin memperkenalkan\b", "writer intro ('izin memperkenalkan')"),
    (r"\b(?:usia|umur) (?:saya )?\d{2}\b", "age in opener"),
    (r"\blulusan\b", "bio-first degree lead ('lulusan')"),
    (r"\bdengan hormat,?\s*saya\b", "formal bio-first lead"),
    (r"\bsemoga (?:bapak|ibu|anda) (?:sehat|dalam keadaan baik)\b", "filler greeting"),
]

CREDENTIAL_NOISE_PATTERNS = [
    r"\bgpa\b", r"\bipk\b", r"\bjuara\b", r"\bpemenang\b", r"\bawards?\b",
    r"\bhonors?\b", r"\bhonours?\b", r"\bfrom [A-Z][\w ]{1,30} (?:university|college|institute)\b",
    r"\buniversitas\b", r"\bstudent council\b", r"\bketua panitia\b",
    r"\bgraduated\b", r"\blulusan\b", r"\b\d{2}\s*(?:years old|tahun)\b",
]

ASK_AND_ROLE_PATTERNS = [
    r"\bapply(?:ing)?\b", r"\brole\b", r"\bposition\b", r"\bopening\b",
    r"\bposting\b", r"\breq[- ]?\w+\b", r"\bchat\b", r"\bcall\b",
    r"\bconversation\b", r"\bdiscuss\b", r"\bminutes?\b", r"\breview\b",
    r"\bshortlist\b", r"\bexploratory\b", r"\bphd\b", r"\bsupervis(?:or|ion)\b",
    r"\bscholarship\b", r"\bask(?:ing)?\b", r"\battached\b", r"\bcv\b", r"\bresume\b",
    r"\bmelamar\b", r"\bposisi\b", r"\bperan\b", r"\blowongan\b",
    r"\bwaktu\b", r"\bmenit\b", r"\bdiskusi\b", r"\bmendiskusikan\b",
    r"\bngobrol\b", r"\bterlampir\b", r"\bbeasiswa\b", r"\bmeminta\b",
]

GENERIC_PRAISE_PATTERNS = [
    r"\binnovative company\b", r"\bindustry leader\b", r"\bleading company\b",
    r"\brenowned\b", r"\bprestigious\b", r"\b(?:big|huge) fan of\b",
    r"\balways admired\b", r"\balways dreamed\b", r"\blove what you(?:'re| are) doing\b",
    r"\bamazing (?:company|team|work)\b", r"\bimpressive (?:company|work|growth)\b",
    r"\bdynamic culture\b", r"\bgreat opportunity for me\b",
    r"\bperusahaan (?:terkemuka|inovatif|luar biasa)\b",
    r"\bsangat mengagumi\b", r"\bpenggemar berat\b", r"\bmimpi saya\b",
    r"\bkesempatan besar bagi saya\b", r"\bbesar harapan saya\b",
]

CLICHE_SLOP_PATTERNS = [
    r"\bdelve\b", r"\btapestry\b", r"\btestament\b", r"\bpivotal\b",
    r"\bbeacon\b", r"\bfostering\b", r"\binterplay\b", r"\bintricacies\b",
    r"\bunderscores\b", r"\bpalpable\b", r"\bpassionate\b", r"\bteam player\b",
    r"\bresults-driven\b", r"\bhard-working\b", r"\bsynergy\b", r"\brockstar\b",
    r"\bninja\b", r"\bguru\b", r"\bproven track record\b", r"\bperfect fit\b",
    r"\bideal candidate\b", r"\bhit the ground running\b", r"\butilize\b",
    r"\bendeavo(?:u)?r\b", r"\bcommence\b", r"\bascertain\b", r"\belucidate\b",
    r"\bameliorate\b", r"\bfacilitate\b", r"\bparamount\b", r"\bmultifaceted\b",
    r"\bfurthermore\b", r"\bsubsequently\b", r"\bin order to\b",
    r"\bdue to the fact that\b", r"\btransform your entire\b",
    r"\bplease find attached\b",
]

VAGUE_SUBJECTS = {
    "introduction", "application", "job application", "quick question",
    "hello", "hi", "perkenalan", "lamaran", "lamaran kerja", "perkenalan & lamaran kerja",
}

SALUTATION_RE = re.compile(
    r"^(?:hi|hello|hey|dear|good\s+(?:morning|afternoon|evening)|halo|hai|selamat\s+(?:pagi|siang|sore|malam)|yth\.?)\b.{0,80}[,:]?\s*$",
    re.IGNORECASE,
)
SIGNOFF_RE = re.compile(
    r"^(?:best(?:\s+regards)?|kind\s+regards|warm\s+regards|regards|sincerely|yours\s+(?:sincerely|faithfully)|thanks|thank\s+you|cheers|salam(?:\s+hangat)?|hormat\s+saya|terima\s+kasih)[,.!]?\s*$",
    re.IGNORECASE,
)
SUBJECT_RE = re.compile(r"^\*{0,2}(?:subject|subjek|re)\*{0,2}\s*:\s*(.+)$", re.IGNORECASE)
PLACEHOLDER_RE = re.compile(
    r"\[(?:fact|metric)\?[^\]]*\]|\[[A-Za-z][^\]\n]{0,40}\]|\b(?:TODO|TBD|XXX)\b",
    re.IGNORECASE,
)
CITATION_RE = re.compile(r"\[\^[^\]]+\]")
FOOTNOTE_DEF_RE = re.compile(r"^\[\^[^\]]+\]:")
NUMBER_RE = re.compile(
    r"(?<![A-Za-z0-9])(?:\$|£|€|Rp\.?\s?)?\d+(?:[.,]\d+)?(?:%|\s*(?:x|ms|s|min|hr|k|m|b|days?|weeks?|months?|quarters?|years?|hari|minggu|bulan|kuartal|tahun))?(?![A-Za-z0-9])",
    re.IGNORECASE,
)


def strip_frontmatter(text: str) -> tuple[str, dict[str, str]]:
    meta: dict[str, str] = {}
    if text.startswith("---\n"):
        end = text.find("\n---", 4)
        if end != -1:
            block = text[4:end]
            for line in block.splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    meta[k.strip().lower()] = v.strip()
            return text[end + 4:].lstrip("\n"), meta
    return text, meta


def split_blocks(body: str) -> tuple[str | None, list[str], int, int, list[str]]:
    subject = None
    draft_notes = 0
    footnote_defs = 0
    kept_lines: list[str] = []

    for raw in body.splitlines():
        line = raw.rstrip()
        stripped = line.strip()
        if FOOTNOTE_DEF_RE.match(stripped):
            footnote_defs += 1
            continue
        if stripped.startswith(">"):
            draft_notes += 1
            continue
        if subject is None:
            m = SUBJECT_RE.match(stripped)
            if m:
                subject = m.group(1).strip()
                continue
        kept_lines.append(line)

    # Group into paragraphs separated by blank lines.
    raw_paras: list[str] = []
    cur: list[str] = []
    for line in kept_lines:
        if not line.strip():
            if cur:
                raw_paras.append(" ".join(x.strip() for x in cur))
                cur = []
        else:
            cur.append(line)
    if cur:
        raw_paras.append(" ".join(x.strip() for x in cur))

    # Strip salutation paragraph and sign-off (+ name) tail.
    paras = list(raw_paras)
    if paras and SALUTATION_RE.match(paras[0]):
        paras = paras[1:]
    # Check last 1-2 paragraphs for sign-off block.
    for idx in range(len(paras) - 1, max(-1, len(paras) - 3), -1):
        first_line_ish = paras[idx]
        # Handle "Best regards, Maya Chen" folded on a single paragraph.
        parts = re.split(r"[,]\s+(?=[A-Z])", first_line_ish, maxsplit=1)
        if SIGNOFF_RE.match(first_line_ish) or (len(parts) == 2 and SIGNOFF_RE.match(parts[0] + ",")):
            paras = paras[:idx]
            break
    # Also handle inline trailing signoff line if a name was folded in without blank line.
    if paras:
        m = re.search(
            r"\s+(?:Best(?:\s+regards)?|Kind\s+regards|Warm\s+regards|Sincerely|Salam\s+hangat|Hormat\s+saya),\s+[A-Z][\w .'-]{1,40}$",
            paras[-1],
        )
        if m:
            paras[-1] = paras[-1][:m.start()].strip()

    raw_text_for_checks = "\n".join(raw_paras)
    if subject:
        raw_text_for_checks = f"Subject: {subject}\n" + raw_text_for_checks
    citation_hits = CITATION_RE.findall(raw_text_for_checks)
    return subject, [p for p in paras if p], draft_notes, len(citation_hits) + (0 if citation_hits else footnote_defs), raw_paras


def find_first_sentence(paragraph: str) -> str:
    clean = CITATION_RE.sub("", paragraph).strip()
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9*\"'(])", clean, maxsplit=1)
    return parts[0].strip() if parts else clean


def find_pattern_hits(text: str, patterns: list[str] | list[tuple[str, str]]) -> list[str]:
    hits: list[str] = []
    for item in patterns:
        if isinstance(item, tuple):
            pat, label = item
        else:
            pat, label = item, item.replace(r"\b", "").replace("\\", "")
        for m in re.finditer(pat, text, re.IGNORECASE):
            token = label if isinstance(item, tuple) else m.group(0)
            if token not in hits:
                hits.append(token)
    return hits


def analyze(text: str, variant: str) -> dict:
    body, meta = strip_frontmatter(text)
    subject, paras, draft_notes, citation_count, _raw_paras = split_blocks(body)

    joined_raw = "\n\n".join(paras)
    joined_clean = CITATION_RE.sub("", joined_raw)
    # Remove footnote markers before word/sentence counts.
    words = re.findall(r"[^\s]+", joined_clean)
    word_count = len(words)

    if variant == "academic":
        min_w, max_w, hard_w = 120, 220, 250
    else:
        min_w, max_w, hard_w = 90, 175, 200

    if word_count < min_w:
        length_band = f"short (<{min_w} words)"
    elif word_count <= max_w:
        length_band = f"target ({min_w}-{max_w} words)"
    elif word_count <= hard_w:
        length_band = f"slightly long ({max_w + 1}-{hard_w} words)"
    else:
        length_band = f"too long (>{hard_w} words)"

    p1 = CITATION_RE.sub("", paras[0]) if paras else ""
    first_sentence = find_first_sentence(p1) if p1 else ""

    bio_first_flags = find_pattern_hits(first_sentence, BIO_FIRST_PATTERNS)
    p1_cred_noise = find_pattern_hits(p1, CREDENTIAL_NOISE_PATTERNS)
    p1_ask_detected = bool(re.search("|".join(ASK_AND_ROLE_PATTERNS), p1, re.IGNORECASE))

    generic_praise = find_pattern_hits(joined_clean, GENERIC_PRAISE_PATTERNS)
    cliches = find_pattern_hits(joined_clean, CLICHE_SLOP_PATTERNS)

    # I / You pronoun balance (EN + ID).
    i_count = len(re.findall(r"\b(?:I|my|me|saya|aku)\b", joined_clean, re.IGNORECASE))
    you_count = len(re.findall(r"\b(?:you|your|yours|anda|bapak|ibu|tim\s+(?:anda|bapak|ibu))\b", joined_clean, re.IGNORECASE))
    i_to_you_ratio = round(i_count / you_count, 2) if you_count else None

    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", joined_clean) if s.strip()]
    max_consec_i = 0
    cur_consec = 0
    for s in sentences:
        if re.match(r"^(?:I|My|Saya)\b", s):
            cur_consec += 1
            max_consec_i = max(max_consec_i, cur_consec)
        else:
            cur_consec = 0

    # Placeholders (exclude footnote markers [^n]).
    text_no_cites = CITATION_RE.sub("", (f"Subject: {subject}\n" if subject else "") + joined_raw)
    placeholders = sorted(set(PLACEHOLDER_RE.findall(text_no_cites)))

    numbers = [m.group(0).strip() for m in NUMBER_RE.finditer(joined_clean)]
    subject_issues: list[str] = []
    if not subject:
        subject_issues.append("missing Subject: line")
    else:
        if len(subject) > 60:
            subject_issues.append(f"subject is {len(subject)} chars (>60)")
        if subject.strip().lower() in VAGUE_SUBJECTS:
            subject_issues.append(f"vague subject ('{subject}')")

    warnings: list[str] = []
    if subject_issues:
        warnings.append("Subject: " + "; ".join(subject_issues))
    if bio_first_flags:
        warnings.append("Sentence 1 looks writer-first/filler: " + ", ".join(bio_first_flags))
    if not p1_ask_detected:
        warnings.append("Paragraph 1 has no obvious role or explicit ask cue — verify manually")
    if p1_cred_noise:
        warnings.append("Paragraph 1 includes bio/credential noise cues: " + ", ".join(p1_cred_noise))
    if generic_praise:
        warnings.append("Generic company praise detected: " + ", ".join(generic_praise))
    if cliches:
        warnings.append("Clichés / AI filler detected: " + ", ".join(cliches))
    if word_count > hard_w:
        warnings.append(f"Body is {word_count} words (>{hard_w} for {variant} variant)")
    if i_to_you_ratio is not None and i_to_you_ratio > 3.0:
        warnings.append(f"I/you ratio is {i_to_you_ratio} (>3.0) — reframe more around recipient needs")
    elif you_count == 0 and word_count > 0:
        warnings.append("Zero 'you/your' (or 'Anda/Bapak/Ibu') references in body")
    if max_consec_i >= 3:
        warnings.append(f"{max_consec_i} consecutive sentences start with I/My/Saya")
    if len(paras) > 4:
        warnings.append(f"{len(paras)} body paragraphs (>4) — consider tightening")

    return {
        "variant": variant,
        "lang": meta.get("lang", "unspecified"),
        "subject": subject,
        "subject_length_chars": len(subject) if subject else 0,
        "body_word_count": word_count,
        "length_band": length_band,
        "paragraph_count": len(paras),
        "first_sentence": first_sentence,
        "bio_first_flags": bio_first_flags,
        "p1_ask_detected": p1_ask_detected,
        "p1_credential_noise_cues": p1_cred_noise,
        "generic_praise": generic_praise,
        "cliches": cliches,
        "numbers_in_body": numbers,
        "i_count": i_count,
        "you_count": you_count,
        "i_to_you_ratio": i_to_you_ratio,
        "max_consecutive_I_starts": max_consec_i,
        "placeholders": placeholders,
        "citation_markers": citation_count,
        "draft_notes": draft_notes,
        "warnings": warnings,
        "human_checklist": [
            "1. Sentence 1 names the recipient's verified need or benefit (not writer intro/bio)?",
            "2. Target role and explicit ask are both clear in paragraph 1?",
            "3. Two-way fit bridge cites specific JD/company work AND specific applicant proof?",
            "4. Credentials are only relevant ones, placed below the reason to read?",
            "5. Zero generic praise and zero unproven claims (opening promise proved in body)?",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Heuristic linter for Vancy cold emails (EN + ID).")
    parser.add_argument("file", help="Path to cold email .md or .txt file")
    parser.add_argument("--variant", choices=["standard", "academic"], default="standard")
    parser.add_argument("--json", action="store_true", help="Print JSON output")
    parser.add_argument("--final", action="store_true", help="Fail if placeholders, citations, or draft notes remain")
    args = parser.parse_args()

    path = Path(args.file)
    if not path.is_file():
        print(f"Error: file not found: {path}", file=sys.stderr)
        return 2
    raw = path.read_bytes()
    if b"\x00" in raw[:4096]:
        print(f"Error: {path} looks like a binary file. Pass .md or .txt only.", file=sys.stderr)
        return 2

    text = raw.decode("utf-8")
    result = analyze(text, args.variant)

    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print(f"File: {path}")
        print(f"Variant: {result['variant']} | Lang: {result['lang']}")
        print(f"Subject ({result['subject_length_chars']} chars): {result['subject'] or '(missing)'}")
        print(f"Body: {result['body_word_count']} words [{result['length_band']}] | {result['paragraph_count']} paragraphs")
        print(f"First sentence: {result['first_sentence']}")
        print(f"P1 ask cue detected: {result['p1_ask_detected']}")
        ratio_str = "no you/your" if result["i_to_you_ratio"] is None else str(result["i_to_you_ratio"])
        print(f"I/you: {result['i_count']}/{result['you_count']} (ratio: {ratio_str}) | max consecutive I-starts: {result['max_consecutive_I_starts']}")
        print(f"Numbers in body: {len(result['numbers_in_body'])}" + (f" ({', '.join(result['numbers_in_body'][:10])})" if result["numbers_in_body"] else ""))
        if result["placeholders"]:
            print(f"placeholders: {', '.join(result['placeholders'])}")
        print(f"citation_markers: {result['citation_markers']} | draft_notes: {result['draft_notes']}")
        if result["warnings"]:
            print("\nWarnings (heuristic):")
            for w in result["warnings"]:
                print(f"  - {w}")
        else:
            print("\nWarnings (heuristic): none")
        print("\nHuman checklist (verify manually):")
        for item in result["human_checklist"]:
            print(f"  [ ] {item}")

    if args.final:
        blockers = []
        if result["placeholders"]:
            blockers.append(f"placeholders remain: {', '.join(result['placeholders'])}")
        if result["citation_markers"]:
            blockers.append(f"{result['citation_markers']} citation marker(s) remain")
        if result["draft_notes"]:
            blockers.append(f"{result['draft_notes']} draft note(s) remain")
        if blockers:
            print("\nFINAL CHECK FAILED: " + "; ".join(blockers), file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
