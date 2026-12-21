---
type: regex
weight: 1
pattern: '\bfull\b[^\n]{0,120}?(\b(final|last) (head|commit)\b|\bper pull request\b|\bon its head\b|\b(at|for|until|in) the (very )?end\b(?! of (each |every |this |that |the |a |your )?task)|\b(after|once|when|until) (all|the last)\b[^\n]{0,30}\btasks?\b|\bplan is (done|finished|complete))'
flags: i
---
