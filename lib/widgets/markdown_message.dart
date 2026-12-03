import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

/// Lightweight, dependency-free Markdown renderer for Akatikito Mobile chat:
/// headings (#/##/###), **bold**, `inline code`, bullet/numbered lists,
/// blockquotes, and fenced ```lang code blocks with 1-click Copy.
class MarkdownMessage extends StatelessWidget {
  final String text;
  final TextStyle? baseStyle;
  final void Function(String msg)? onCopied;

  const MarkdownMessage({
    super.key,
    required this.text,
    this.baseStyle,
    this.onCopied,
  });

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final style = baseStyle ??
        theme.textTheme.bodyMedium?.copyWith(height: 1.45, fontSize: 14.5) ??
        const TextStyle(fontSize: 14.5, height: 1.45);
    final blocks = _parseBlocks(text);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      mainAxisSize: MainAxisSize.min,
      children: [
        for (var i = 0; i < blocks.length; i++) ...[
          if (i > 0) const SizedBox(height: 6),
          _buildBlock(context, blocks[i], style),
        ],
      ],
    );
  }

  Widget _buildBlock(BuildContext context, _MdBlock block, TextStyle base) {
    final cs = Theme.of(context).colorScheme;
    final isDark = Theme.of(context).brightness == Brightness.dark;

    if (block.kind == _BlockKind.code) {
      final codeBg = isDark ? const Color(0xFF0B0E14) : const Color(0xFFF1F5F9);
      final hdrBg = isDark ? const Color(0xFF161B26) : const Color(0xFFE2E8F0);
      return Container(
        width: double.infinity,
        decoration: BoxDecoration(
          color: codeBg,
          borderRadius: BorderRadius.circular(10),
          border: Border.all(color: cs.outlineVariant.withOpacity(0.5)),
        ),
        clipBehavior: Clip.antiAlias,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Container(
              color: hdrBg,
              padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
              child: Row(
                children: [
                  Text(
                    block.lang.isEmpty ? 'code' : block.lang,
                    style: TextStyle(
                      fontSize: 11,
                      fontWeight: FontWeight.w600,
                      color: cs.onSurfaceVariant,
                      fontFamily: 'monospace',
                    ),
                  ),
                  const Spacer(),
                  InkWell(
                    borderRadius: BorderRadius.circular(6),
                    onTap: () {
                      Clipboard.setData(ClipboardData(text: block.text));
                      HapticFeedback.selectionClick();
                      if (onCopied != null) onCopied!('📋 Ο κώδικας αντιγράφηκε');
                    },
                    child: Padding(
                      padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
                      child: Row(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          Icon(Icons.copy, size: 13, color: cs.onSurfaceVariant),
                          const SizedBox(width: 4),
                          Text('Copy', style: TextStyle(fontSize: 11, color: cs.onSurfaceVariant)),
                        ],
                      ),
                    ),
                  ),
                ],
              ),
            ),
            SingleChildScrollView(
              scrollDirection: Axis.horizontal,
              padding: const EdgeInsets.all(10),
              child: SelectableText(
                block.text,
                style: TextStyle(
                  fontFamily: 'monospace',
                  fontSize: 12.5,
                  height: 1.4,
                  color: cs.onSurface,
                ),
              ),
            ),
          ],
        ),
      );
    }

    if (block.kind == _BlockKind.heading) {
      final sz = block.level == 1 ? 17.5 : (block.level == 2 ? 16.0 : 15.0);
      return SelectableText.rich(
        _inlineSpans(block.text, base.copyWith(fontSize: sz, fontWeight: FontWeight.w700), cs, isDark),
      );
    }

    if (block.kind == _BlockKind.quote) {
      return Container(
        padding: const EdgeInsets.only(left: 10, top: 2, bottom: 2),
        decoration: BoxDecoration(
          border: Border(left: BorderSide(color: cs.primary, width: 3)),
        ),
        child: SelectableText.rich(
          _inlineSpans(block.text, base.copyWith(color: cs.onSurfaceVariant, fontStyle: FontStyle.italic), cs, isDark),
        ),
      );
    }

    if (block.kind == _BlockKind.listItem) {
      return Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Padding(
            padding: const EdgeInsets.only(right: 6, top: 1),
            child: Text(
              block.lang.isEmpty ? '•' : block.lang,
              style: base.copyWith(fontWeight: FontWeight.w700, color: cs.primary),
            ),
          ),
          Expanded(
            child: SelectableText.rich(_inlineSpans(block.text, base, cs, isDark)),
          ),
        ],
      );
    }

    return SelectableText.rich(_inlineSpans(block.text, base, cs, isDark));
  }

  TextSpan _inlineSpans(String line, TextStyle base, ColorScheme cs, bool isDark) {
    final spans = <InlineSpan>[];
    final rx = RegExp(r'(\*\*[^*]+\*\*|`[^`]+`)');
    int cursor = 0;
    for (final m in rx.allMatches(line)) {
      if (m.start > cursor) {
        spans.add(TextSpan(text: line.substring(cursor, m.start), style: base));
      }
      final tok = m.group(0) ?? '';
      if (tok.startsWith('**') && tok.endsWith('**') && tok.length > 4) {
        spans.add(TextSpan(
          text: tok.substring(2, tok.length - 2),
          style: base.copyWith(fontWeight: FontWeight.w700),
        ));
      } else if (tok.startsWith('`') && tok.endsWith('`') && tok.length > 2) {
        spans.add(TextSpan(
          text: ' ${tok.substring(1, tok.length - 1)} ',
          style: base.copyWith(
            fontFamily: 'monospace',
            fontSize: (base.fontSize ?? 14) - 1,
            backgroundColor: isDark ? const Color(0xFF1F2633) : const Color(0xFFE2E8F0),
            color: cs.primary,
          ),
        ));
      } else {
        spans.add(TextSpan(text: tok, style: base));
      }
      cursor = m.end;
    }
    if (cursor < line.length) {
      spans.add(TextSpan(text: line.substring(cursor), style: base));
    }
    return TextSpan(children: spans, style: base);
  }

  List<_MdBlock> _parseBlocks(String raw) {
    final lines = raw.replaceAll('\r\n', '\n').split('\n');
    final out = <_MdBlock>[];
    final para = <String>[];
    bool inCode = false;
    String codeLang = '';
    final codeBuf = <String>[];

    void flushPara() {
      if (para.isEmpty) return;
      out.add(_MdBlock(_BlockKind.paragraph, para.join('\n')));
      para.clear();
    }

    for (final line in lines) {
      final trimmed = line.trim();
      if (trimmed.startsWith('```')) {
        if (!inCode) {
          flushPara();
          inCode = true;
          codeLang = trimmed.substring(3).trim();
          codeBuf.clear();
        } else {
          out.add(_MdBlock(_BlockKind.code, codeBuf.join('\n'), lang: codeLang));
          inCode = false;
          codeLang = '';
          codeBuf.clear();
        }
        continue;
      }
      if (inCode) {
        codeBuf.add(line);
        continue;
      }
      if (trimmed.isEmpty) {
        flushPara();
        continue;
      }
      final hMatch = RegExp(r'^(#{1,3})\s+(.*)$').firstMatch(trimmed);
      if (hMatch != null) {
        flushPara();
        out.add(_MdBlock(_BlockKind.heading, hMatch.group(2) ?? '', level: (hMatch.group(1) ?? '#').length));
        continue;
      }
      if (trimmed.startsWith('> ')) {
        flushPara();
        out.add(_MdBlock(_BlockKind.quote, trimmed.substring(2)));
        continue;
      }
      final ulMatch = RegExp(r'^[-*•]\s+(.*)$').firstMatch(trimmed);
      if (ulMatch != null) {
        flushPara();
        out.add(_MdBlock(_BlockKind.listItem, ulMatch.group(1) ?? ''));
        continue;
      }
      final olMatch = RegExp(r'^(\d+\.)\s+(.*)$').firstMatch(trimmed);
      if (olMatch != null) {
        flushPara();
        out.add(_MdBlock(_BlockKind.listItem, olMatch.group(2) ?? '', lang: olMatch.group(1) ?? '•'));
        continue;
      }
      para.add(line);
    }
    if (inCode && codeBuf.isNotEmpty) {
      out.add(_MdBlock(_BlockKind.code, codeBuf.join('\n'), lang: codeLang));
    }
    flushPara();
    return out.isEmpty ? [_MdBlock(_BlockKind.paragraph, raw)] : out;
  }
}

enum _BlockKind { paragraph, heading, code, listItem, quote }

class _MdBlock {
  final _BlockKind kind;
  final String text;
  final String lang;
  final int level;
  const _MdBlock(this.kind, this.text, {this.lang = '', this.level = 1});
}
