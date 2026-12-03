part of '../main.dart';

extension _ChatTabExt on _AkatikitoMobileAppState {
  Widget _buildSessionsDrawer(BuildContext ctx) {
    return Drawer(
      child: SafeArea(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 14, 16, 8),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text('Akatikito Mobile', style: Theme.of(ctx).textTheme.titleLarge),
                  const SizedBox(height: 4),
                  Text(_client.usePcCore ? t('engine_pc') : t('engine_local'), style: Theme.of(ctx).textTheme.bodySmall),
                ],
              ),
            ),
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 6),
              child: FilledButton.icon(
                onPressed: () async {
                  await _client.newSession();
                  _updateState(() {
                    _messages.clear();
                    _streamingText = '';
                    _liveSteps.clear();
                    _lastDoneSummary = '';
                    _tabIndex = 1;
                  });
                  _refreshSessionsAndRoutines();
                  if (ctx.mounted) Navigator.of(ctx).maybePop();
                },
                icon: const Icon(Icons.add),
                label: Text(t('new_chat')),
              ),
            ),
            ListTile(
              dense: true,
              leading: const Icon(Icons.home_outlined, size: 20),
              title: const Text('Αρχική'),
              onTap: () {
                _updateState(() => _tabIndex = 0);
                Navigator.of(ctx).maybePop();
              },
            ),
            ListTile(
              dense: true,
              leading: const Icon(Icons.sync_alt_rounded, size: 20),
              title: const Text('Μεταφορές Αρχείων'),
              onTap: () {
                Navigator.of(ctx).maybePop();
                _openTransfersScreen(ctx);
              },
            ),
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 6),
              child: DropdownButtonFormField<String>(
                value: _modes.contains(_mode) ? _mode : 'auto',
                decoration: InputDecoration(labelText: t('mode'), border: const OutlineInputBorder(), isDense: true),
                items: _modes.map((m) => DropdownMenuItem(value: m, child: Text(m))).toList(),
                onChanged: (v) async {
                  if (v == null) return;
                  _updateState(() => _mode = v);
                  await _client.setMode(v);
                },
              ),
            ),
            const Divider(),
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 4),
              child: Row(
                mainAxisAlignment: MainAxisAlignment.spaceBetween,
                children: [
                  Text(t('sessions'), style: Theme.of(ctx).textTheme.titleSmall),
                  IconButton(icon: const Icon(Icons.refresh, size: 18), onPressed: _refreshSessionsAndRoutines),
                ],
              ),
            ),
            Expanded(
              child: _sessions.isEmpty
                  ? Center(child: Text(t('no_sessions'), style: Theme.of(ctx).textTheme.bodySmall))
                  : ListView.builder(
                      itemCount: _sessions.length,
                      itemBuilder: (_, i) {
                        final s = Map<String, dynamic>.from(_sessions[i] as Map);
                        return ListTile(
                          dense: true,
                          leading: const Icon(Icons.chat_outlined, size: 18),
                          title: Text((s['title'] ?? s['id'] ?? 'Chat').toString(), maxLines: 1, overflow: TextOverflow.ellipsis),
                          subtitle: Text((s['updated'] ?? '').toString(), style: const TextStyle(fontSize: 11)),
                          onTap: () => _openSessionItem(ctx, s),
                          trailing: IconButton(
                            icon: const Icon(Icons.delete_outline, size: 18),
                            onPressed: () async {
                              await _client.deleteSession((s['id'] ?? '').toString(), (s['project'] ?? '').toString());
                              _refreshSessionsAndRoutines();
                            },
                          ),
                        );
                      },
                    ),
            ),
          ],
        ),
      ),
    );
  }

  Future<void> _saveSmartRouting() async {
    final f = _fastModelCtrl.text.trim();
    final s = _smartModelCtrl.text.trim();
    final res = await _client.setPreferences({
      'fast_provider': _fastProvider,
      'fast_model': f,
      'smart_provider': _smartProvider,
      'smart_model': s,
      'auto_mode': _useAutoRouting,
    });
    if (!mounted) return;
    if (_hasErr(res)) {
      _toast('⚠️ ${res['error']}');
      return;
    }
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString('fast_provider', _fastProvider);
    await prefs.setString('fast_model', f);
    await prefs.setString('smart_provider', _smartProvider);
    await prefs.setString('smart_model', s);
    await prefs.setBool('use_auto_routing', _useAutoRouting);
    _updateState(() {});
    _toast('✅ Αποθηκεύτηκε το Smart Model Routing');
  }

  Future<void> _openModelPickerSheet(BuildContext ctx) async {
    final models = <String>{
      ..._availableModels,
      if (_activeModel.isNotEmpty) _activeModel,
      if (_fastModelCtrl.text.trim().isNotEmpty) _fastModelCtrl.text.trim(),
      if (_smartModelCtrl.text.trim().isNotEmpty) _smartModelCtrl.text.trim(),
    }.toList();

    await showModalBottomSheet<void>(
      context: ctx,
      showDragHandle: true,
      builder: (sCtx) => SafeArea(
        child: Padding(
          padding: const EdgeInsets.fromLTRB(16, 4, 16, 18),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Text('🤖 Επιλογή Μοντέλου', style: Theme.of(sCtx).textTheme.titleMedium),
              const SizedBox(height: 10),
              ListTile(
                dense: true,
                leading: const Icon(Icons.auto_awesome),
                title: const Text('Auto (Smart Routing)'),
                subtitle: Text(
                  (_fastModelCtrl.text.isNotEmpty || _smartModelCtrl.text.isNotEmpty)
                      ? '⚡ ${_fastModelCtrl.text.isEmpty ? "default" : _fastModelCtrl.text} · 🧠 ${_smartModelCtrl.text.isEmpty ? "default" : _smartModelCtrl.text}'
                      : 'Αυτόματη επιλογή από τις Ρυθμίσεις',
                  style: const TextStyle(fontSize: 11.5),
                ),
                trailing: _useAutoRouting ? const Icon(Icons.check, color: Colors.green) : null,
                onTap: () async {
                  final res = await _client.setPreferences({'auto_mode': true});
                  if (!mounted) return;
                  if (_hasErr(res)) {
                    _toast('⚠️ ${res['error']}');
                    return;
                  }
                  _updateState(() => _useAutoRouting = true);
                  final prefs = await SharedPreferences.getInstance();
                  await prefs.setBool('use_auto_routing', true);
                  if (sCtx.mounted) Navigator.pop(sCtx);
                  _toast('🤖 Auto (Smart Routing)');
                },
              ),
              const Divider(height: 12),
              Wrap(
                spacing: 8,
                runSpacing: 6,
                children: [
                  for (final m in models)
                    ChoiceChip(
                      label: Text(m, style: const TextStyle(fontSize: 12)),
                      selected: !_useAutoRouting && m == _activeModel,
                      onSelected: (_) async {
                        final res = await _client.setPreferences({'model': m, 'auto_mode': false});
                        if (!mounted) return;
                        if (_hasErr(res)) {
                          _toast('⚠️ ${res['error']}');
                        } else {
                          _updateState(() {
                            _useAutoRouting = false;
                            _activeModel = m;
                            _modelCtrl.text = m;
                          });
                          final prefs = await SharedPreferences.getInstance();
                          await prefs.setString('model', m);
                          await prefs.setBool('use_auto_routing', false);
                          if (sCtx.mounted) Navigator.pop(sCtx);
                          _toast('🤖 Μοντέλο: $m');
                        }
                      },
                    ),
                ],
              ),
            ],
          ),
        ),
      ),
    );
  }

  void _openQuickCommandsSheet(BuildContext ctx) {
    final quickCmds = <Map<String, String>>[
      {'title': '🔍 Έλεγχος Project & Κώδικα', 'prompt': 'Κάνε μια γρήγορη επισκόπηση του project και πες μου την κατάστασή του.'},
      {'title': '🛡️ Έλεγχος Ασφαλείας', 'prompt': 'Τρέξε security_audit (action=code) στο project και πες μου αν υπάρχουν κενά ή secrets.'},
      {'title': '🧹 Σάρωση Δίσκου', 'prompt': 'Τρέξε disk_cleanup (action=scan) και πες μου πόσο χώρο μπορώ να ελευθερώσω.'},
      {'title': '📝 Σύνοψη Συνομιλίας', 'prompt': 'Κάνε μια σύντομη σύνοψη με τα κυριότερα σημεία που κάναμε μέχρι τώρα.'},
    ];
    showModalBottomSheet(
      context: ctx,
      showDragHandle: true,
      builder: (sCtx) => SafeArea(
        child: ListView(
          shrinkWrap: true,
          padding: const EdgeInsets.fromLTRB(16, 4, 16, 16),
          children: [
            Text('⚡ Γρήγορες Εντολές & Ρουτίνες', style: Theme.of(sCtx).textTheme.titleMedium),
            const SizedBox(height: 8),
            for (final c in quickCmds)
              ListTile(
                dense: true,
                title: Text(c['title'] ?? ''),
                onTap: () {
                  Navigator.pop(sCtx);
                  _sendPrompt(c['prompt'] ?? '');
                },
              ),
            if (_routines.isNotEmpty) ...[
              const Divider(),
              for (final r in _routines)
                ListTile(
                  dense: true,
                  leading: const Icon(Icons.bolt, size: 18),
                  title: Text((r['name'] ?? '').toString()),
                  onTap: () {
                    Navigator.pop(sCtx);
                    _sendPrompt((r['prompt'] ?? '').toString());
                  },
                ),
            ],
          ],
        ),
      ),
    );
  }

  Widget _buildInlineLiveSteps(BuildContext ctx) {
    final cs = Theme.of(ctx).colorScheme;
    final secs = _busyStartedAt != null ? DateTime.now().difference(_busyStartedAt!).inSeconds : 0;
    return Container(
      margin: const EdgeInsets.symmetric(vertical: 6),
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
      decoration: BoxDecoration(
        color: cs.surfaceContainerHighest.withOpacity(0.65),
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: cs.outlineVariant.withOpacity(0.4)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        mainAxisSize: MainAxisSize.min,
        children: [
          InkWell(
            onTap: _liveSteps.isNotEmpty ? () => _updateState(() => _stepsExpanded = !_stepsExpanded) : null,
            child: Row(
              children: [
                if (_busy) ...[
                  const SizedBox(width: 14, height: 14, child: CircularProgressIndicator(strokeWidth: 2)),
                  const SizedBox(width: 8),
                ] else ...[
                  Icon(Icons.check_circle_outline, size: 16, color: Colors.green.shade400),
                  const SizedBox(width: 6),
                ],
                Expanded(
                  child: Text(
                    _busy
                        ? '${_livePhase.isNotEmpty ? _livePhase : '⚡ Δουλεύει…'}${secs > 0 ? ' · ${secs}s' : ''}'
                        : '${_lastDoneSummary.isNotEmpty ? _lastDoneSummary : 'Ολοκληρώθηκε'} · ${_liveSteps.length} βήματα',
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: const TextStyle(fontSize: 12.5, fontWeight: FontWeight.w600),
                  ),
                ),
                if (_liveSteps.isNotEmpty)
                  Icon(_stepsExpanded ? Icons.expand_less : Icons.expand_more, size: 18, color: cs.onSurfaceVariant),
                if (!_busy)
                  InkWell(
                    onTap: () => _updateState(() {
                      _liveSteps.clear();
                      _stepsExpanded = false;
                    }),
                    child: Padding(
                      padding: const EdgeInsets.only(left: 6),
                      child: Icon(Icons.close, size: 16, color: cs.onSurfaceVariant),
                    ),
                  ),
              ],
            ),
          ),
          if (_busy) ...[
            const SizedBox(height: 6),
            const LinearProgressIndicator(minHeight: 2.5),
          ],
          if (_stepsExpanded || (_busy && _liveSteps.isNotEmpty)) ...[
            const SizedBox(height: 6),
            for (final step in (_stepsExpanded
                ? _liveSteps
                : _liveSteps.sublist(_liveSteps.length > 3 ? _liveSteps.length - 3 : 0)))
              Padding(
                padding: const EdgeInsets.only(bottom: 2),
                child: Text(
                  step,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(fontSize: 11.5, color: cs.onSurfaceVariant),
                ),
              ),
          ],
        ],
      ),
    );
  }

  Widget _buildChatTab(BuildContext ctx) {
    final shownModel = _activeModel.isNotEmpty ? _activeModel : _modelCtrl.text;
    final cs = Theme.of(ctx).colorScheme;
    final isDark = Theme.of(ctx).brightness == Brightness.dark;
    final showInlineActivity = _busy || _liveSteps.isNotEmpty;
    final totalItems = _messages.length + (_streamingText.isNotEmpty ? 1 : 0) + (showInlineActivity ? 1 : 0);

    return Column(
      children: [
        if ((!_engineReady ||
                (_client.usePcCore && !_pcOnline) ||
                (!_client.usePcCore && !_connected)) &&
            _engineBanner.isNotEmpty)
          MaterialBanner(
            content: Text(_engineBanner, style: const TextStyle(fontSize: 12)),
            actions: [
              TextButton(onPressed: () => _updateState(() => _tabIndex = 4), child: Text(t('tab_settings'))),
            ],
          ),
        SingleChildScrollView(
          scrollDirection: Axis.horizontal,
          padding: const EdgeInsets.fromLTRB(12, 6, 12, 4),
          child: Row(
            children: [
              ActionChip(
                avatar: Icon(_useAutoRouting ? Icons.auto_awesome : Icons.memory, size: 15, color: cs.primary),
                label: Text(
                  _useAutoRouting ? 'Auto · $shownModel ▾' : '$shownModel ▾',
                  style: const TextStyle(fontSize: 12, fontWeight: FontWeight.w500),
                ),
                visualDensity: VisualDensity.compact,
                onPressed: () => _openModelPickerSheet(ctx),
              ),
              const SizedBox(width: 6),
              InkWell(
                borderRadius: BorderRadius.circular(16),
                onTap: () {
                  if (_hasSavedPc) {
                    _togglePcCoreSwitch(ctx, !_client.usePcCore);
                  } else {
                    _updateState(() => _tabIndex = 4);
                  }
                },
                child: Container(
                  padding: const EdgeInsets.symmetric(horizontal: 9, vertical: 5),
                  decoration: BoxDecoration(
                    color: cs.surfaceContainerHighest,
                    borderRadius: BorderRadius.circular(16),
                  ),
                  child: Row(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Container(
                        width: 7,
                        height: 7,
                        decoration: BoxDecoration(
                          shape: BoxShape.circle,
                          color: _client.usePcCore
                              ? (!_pcOnline
                                  ? Colors.redAccent
                                  : (_client.pcUrl.contains('100.') ? Colors.purpleAccent : Colors.greenAccent.shade400))
                              : (_connected ? Colors.greenAccent.shade400 : Colors.amberAccent),
                        ),
                      ),
                      const SizedBox(width: 5),
                      Text(
                        _client.usePcCore
                            ? (!_pcOnline ? 'PC Offline' : (_client.pcUrl.contains('100.') ? 'PC · Tailscale' : 'PC · LAN'))
                            : (_connected ? 'Local · Ready' : 'Local · Setup'),
                        style: const TextStyle(fontSize: 11.5, fontWeight: FontWeight.w500),
                      ),
                    ],
                  ),
                ),
              ),
              if (_busy) ...[
                const SizedBox(width: 6),
                Chip(
                  avatar: const SizedBox(width: 13, height: 13, child: CircularProgressIndicator(strokeWidth: 2)),
                  label: Text(
                    _approvals.isNotEmpty
                        ? '⚠️ Έγκριση (${_approvals.length})'
                        : '⚡ ${_busyStartedAt != null ? '${DateTime.now().difference(_busyStartedAt!).inSeconds}s' : '…'}',
                    style: const TextStyle(fontSize: 11.5),
                  ),
                  visualDensity: VisualDensity.compact,
                ),
              ],
            ],
          ),
        ),
        Expanded(
          child: _messages.isEmpty && _streamingText.isEmpty && !showInlineActivity
              ? ListView(
                  padding: const EdgeInsets.all(20),
                  children: [
                    const SizedBox(height: 28),
                    Center(
                      child: Container(
                        width: 52,
                        height: 52,
                        alignment: Alignment.center,
                        decoration: BoxDecoration(
                          color: cs.onSurface,
                          borderRadius: BorderRadius.circular(16),
                        ),
                        child: Text(
                          'A',
                          style: TextStyle(
                            color: cs.surface,
                            fontWeight: FontWeight.w700,
                            fontSize: 26,
                          ),
                        ),
                      ),
                    ),
                    const SizedBox(height: 16),
                    Text(
                      _client.usePcCore ? (_pcOnline ? t('engine_pc') : 'PC Offline') : t('engine_local'),
                      textAlign: TextAlign.center,
                      style: Theme.of(ctx).textTheme.titleMedium?.copyWith(fontWeight: FontWeight.w600),
                    ),
                    const SizedBox(height: 4),
                    Text(
                      _connected ? '$_provider · ${_modelCtrl.text}' : t('connect'),
                      textAlign: TextAlign.center,
                      style: Theme.of(ctx).textTheme.bodySmall,
                    ),
                    if (!_connected && !_client.usePcCore) ...[
                      const SizedBox(height: 14),
                      Center(
                        child: FilledButton.tonalIcon(
                          onPressed: () => _updateState(() => _tabIndex = 4),
                          icon: const Icon(Icons.key_outlined, size: 18),
                          label: const Text('Ρύθμιση API Key (Αυτόνομο Local)'),
                        ),
                      ),
                    ],
                    if (_routines.isNotEmpty) ...[
                      const SizedBox(height: 22),
                      Text(t('routines'), style: Theme.of(ctx).textTheme.titleSmall),
                      const SizedBox(height: 8),
                      Wrap(
                        spacing: 8,
                        runSpacing: 8,
                        children: [
                          for (final r in _routines)
                            ActionChip(
                              avatar: Icon(Icons.bolt, size: 16, color: cs.primary),
                              label: Text((r['name'] ?? '').toString()),
                              onPressed: () => _sendPrompt((r['prompt'] ?? '').toString()),
                            ),
                        ],
                      ),
                    ],
                  ],
                )
              : Stack(
                  children: [
                    NotificationListener<ScrollNotification>(
                      onNotification: (n) {
                        if (_chatScrollCtrl.hasClients) {
                          final far = (_chatScrollCtrl.position.maxScrollExtent - _chatScrollCtrl.position.pixels) > 180;
                          if (far != _showScrollDown) _updateState(() => _showScrollDown = far);
                        }
                        return false;
                      },
                      child: ListView.builder(
                        controller: _chatScrollCtrl,
                        padding: const EdgeInsets.fromLTRB(12, 8, 12, 16),
                        itemCount: totalItems,
                        itemBuilder: (_, i) {
                          if (showInlineActivity && i == totalItems - 1) {
                            return _buildInlineLiveSteps(ctx);
                          }
                          final isStream = i >= _messages.length;
                          final m = isStream
                              ? {'role': 'assistant', 'text': _streamingText, 'model': _activeModel}
                              : _messages[i];
                          final isUser = m['role'] == 'user';
                          final msgText = m['text'] ?? '';
                          final msgModel = (m['model'] ?? '').trim();
                          final isSpeaking = _speakingIdx == i;

                          if (isUser) {
                            return Align(
                              alignment: Alignment.centerRight,
                              child: Container(
                                margin: const EdgeInsets.symmetric(vertical: 5),
                                padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
                                constraints: BoxConstraints(maxWidth: MediaQuery.of(ctx).size.width * 0.80),
                                decoration: BoxDecoration(
                                  color: isDark ? const Color(0xFF1D4ED8) : const Color(0xFF2563EB),
                                  borderRadius: const BorderRadius.only(
                                    topLeft: Radius.circular(18),
                                    topRight: Radius.circular(18),
                                    bottomLeft: Radius.circular(18),
                                    bottomRight: Radius.circular(5),
                                  ),
                                ),
                                child: SelectableText(
                                  msgText,
                                  style: const TextStyle(color: Colors.white, fontSize: 14.5, height: 1.4),
                                ),
                              ),
                            );
                          }

                          String? prevUserPrompt;
                          if (!isStream && i > 0) {
                            for (var j = i - 1; j >= 0; j--) {
                              if (_messages[j]['role'] == 'user') {
                                prevUserPrompt = _messages[j]['text'];
                                break;
                              }
                            }
                          }

                          return Container(
                            margin: const EdgeInsets.symmetric(vertical: 6),
                            padding: const EdgeInsets.fromLTRB(4, 4, 4, 6),
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              mainAxisSize: MainAxisSize.min,
                              children: [
                                MarkdownMessage(
                                  text: msgText,
                                  onCopied: (msg) => _toast(msg),
                                ),
                                if (!isStream && msgText.isNotEmpty) ...[
                                  const SizedBox(height: 6),
                                  Row(
                                    children: [
                                      if (msgModel.isNotEmpty)
                                        Flexible(
                                          child: Text(
                                            '🤖 $msgModel',
                                            style: TextStyle(fontSize: 11, color: cs.onSurfaceVariant),
                                            overflow: TextOverflow.ellipsis,
                                          ),
                                        ),
                                      const SizedBox(width: 8),
                                      InkWell(
                                        borderRadius: BorderRadius.circular(6),
                                        onTap: () {
                                          Clipboard.setData(ClipboardData(text: msgText));
                                          HapticFeedback.selectionClick();
                                          _toast('📋 Αντιγράφηκε');
                                        },
                                        child: Padding(
                                          padding: const EdgeInsets.all(4),
                                          child: Icon(Icons.copy, size: 15, color: cs.onSurfaceVariant),
                                        ),
                                      ),
                                      const SizedBox(width: 4),
                                      InkWell(
                                        borderRadius: BorderRadius.circular(6),
                                        onTap: () async {
                                          if (isSpeaking) {
                                            await _client.stopSpeaking();
                                            _updateState(() => _speakingIdx = -1);
                                          } else {
                                            _updateState(() => _speakingIdx = i);
                                            await _client.speakText(msgText, _lang);
                                          }
                                        },
                                        child: Padding(
                                          padding: const EdgeInsets.all(4),
                                          child: Icon(
                                            isSpeaking ? Icons.stop_circle_outlined : Icons.volume_up_outlined,
                                            size: 16,
                                            color: isSpeaking ? cs.primary : cs.onSurfaceVariant,
                                          ),
                                        ),
                                      ),
                                      if (prevUserPrompt != null && prevUserPrompt.isNotEmpty && !_busy) ...[
                                        const SizedBox(width: 4),
                                        InkWell(
                                          borderRadius: BorderRadius.circular(6),
                                          onTap: () => _sendPrompt(prevUserPrompt),
                                          child: Padding(
                                            padding: const EdgeInsets.all(4),
                                            child: Icon(Icons.refresh, size: 16, color: cs.onSurfaceVariant),
                                          ),
                                        ),
                                      ],
                                    ],
                                  ),
                                ],
                              ],
                            ),
                          );
                        },
                      ),
                    ),
                    if (_showScrollDown)
                      Positioned(
                        right: 14,
                        bottom: 10,
                        child: FloatingActionButton.small(
                          heroTag: 'chat_scroll_down',
                          onPressed: () => _scrollChatToBottom(force: true),
                          child: const Icon(Icons.arrow_downward, size: 18),
                        ),
                      ),
                  ],
                ),
        ),
        if (_approvals.isNotEmpty)
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
            child: Card(
              color: cs.tertiaryContainer,
              child: Padding(
                padding: const EdgeInsets.all(12),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text('🛡️ ${t('approval_needed')}', style: const TextStyle(fontWeight: FontWeight.bold)),
                    const SizedBox(height: 4),
                    Text(
                      '${_approvals.first['kind'] ?? ''}: ${_approvals.first['details'] ?? ''}',
                      maxLines: 4,
                      overflow: TextOverflow.ellipsis,
                      style: const TextStyle(fontFamily: 'monospace', fontSize: 12),
                    ),
                    const SizedBox(height: 8),
                    Wrap(
                      spacing: 8,
                      children: [
                        FilledButton(
                          onPressed: () {
                            HapticFeedback.selectionClick();
                            _client.answerApproval((_approvals.first['id'] ?? '').toString(), true);
                          },
                          child: Text(t('approve')),
                        ),
                        FilledButton.tonal(
                          onPressed: () {
                            HapticFeedback.selectionClick();
                            _client.answerApproval((_approvals.first['id'] ?? '').toString(), true, always: true);
                          },
                          child: const Text('Πάντα'),
                        ),
                        OutlinedButton(
                          onPressed: () {
                            HapticFeedback.selectionClick();
                            _client.answerApproval((_approvals.first['id'] ?? '').toString(), false);
                          },
                          child: Text(t('deny')),
                        ),
                      ],
                    ),
                  ],
                ),
              ),
            ),
          ),
        if (_pendingAttachments.isNotEmpty)
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 10),
            child: Wrap(
              spacing: 6,
              children: [
                for (var i = 0; i < _pendingAttachments.length; i++)
                  Chip(
                    label: Text((_pendingAttachments[i]['name'] ?? 'file').toString()),
                    onDeleted: () => _updateState(() => _pendingAttachments.removeAt(i)),
                  ),
              ],
            ),
          ),
        SafeArea(
          child: Padding(
            padding: const EdgeInsets.fromLTRB(12, 6, 12, 10),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                if (_queuedMessages.isNotEmpty)
                  Container(
                    margin: const EdgeInsets.only(bottom: 6),
                    padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
                    decoration: BoxDecoration(
                      color: cs.surfaceContainerHighest,
                      borderRadius: BorderRadius.circular(14),
                    ),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        Row(
                          children: [
                            Expanded(
                              child: Text(
                                '📥 Στην ουρά (${_queuedMessages.length})',
                                style: Theme.of(ctx).textTheme.labelMedium,
                              ),
                            ),
                            TextButton(
                              onPressed: _clearQueuedMessages,
                              style: TextButton.styleFrom(visualDensity: VisualDensity.compact),
                              child: const Text('Καθαρισμός'),
                            ),
                          ],
                        ),
                        for (final q in _queuedMessages)
                          if (q is Map)
                            Row(
                              children: [
                                Expanded(
                                  child: Text(
                                    (q['text'] ?? '').toString(),
                                    maxLines: 1,
                                    overflow: TextOverflow.ellipsis,
                                    style: Theme.of(ctx).textTheme.bodySmall,
                                  ),
                                ),
                                IconButton(
                                  icon: const Icon(Icons.close, size: 16),
                                  visualDensity: VisualDensity.compact,
                                  onPressed: () => _removeQueuedMessage((q['id'] ?? '').toString()),
                                ),
                              ],
                            ),
                      ],
                    ),
                  ),
                ValueListenableBuilder<TextEditingValue>(
                  valueListenable: _promptCtrl,
                  builder: (context, val, _) {
                    final hasText = val.text.trim().isNotEmpty || _pendingAttachments.isNotEmpty;
                    return Container(
                      padding: const EdgeInsets.fromLTRB(12, 8, 8, 6),
                      decoration: BoxDecoration(
                        color: cs.surfaceContainerHighest,
                        borderRadius: BorderRadius.circular(16),
                        border: Border.all(color: cs.outlineVariant, width: 1),
                      ),
                      child: Column(
                        mainAxisSize: MainAxisSize.min,
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [
                          TextField(
                            controller: _promptCtrl,
                            minLines: 1,
                            maxLines: 5,
                            textInputAction: TextInputAction.newline,
                            decoration: InputDecoration(
                              hintText: _busy ? 'Γράψε επόμενο μήνυμα για την ουρά…' : t('prompt_hint'),
                              border: InputBorder.none,
                              contentPadding: const EdgeInsets.symmetric(horizontal: 2, vertical: 6),
                              isDense: true,
                            ),
                          ),
                          const SizedBox(height: 4),
                          Row(
                            children: [
                              IconButton(
                                icon: const Icon(Icons.add_circle_outline, size: 20),
                                tooltip: t('attach'),
                                visualDensity: VisualDensity.compact,
                                onPressed: () => _pickAttachment(ctx),
                              ),
                              IconButton(
                                icon: const Icon(Icons.bolt_outlined, size: 20),
                                tooltip: 'Γρήγορες εντολές (/)',
                                visualDensity: VisualDensity.compact,
                                onPressed: () => _openQuickCommandsSheet(ctx),
                              ),
                              if (!_busy)
                                IconButton(
                                  icon: const Icon(Icons.mic_none_outlined, size: 20),
                                  tooltip: 'Φωνητική υπαγόρευση',
                                  visualDensity: VisualDensity.compact,
                                  onPressed: _startVoiceInput,
                                ),
                              const Spacer(),
                              if (_busy && hasText) ...[
                                IconButton.filledTonal(
                                  onPressed: () => _sendPrompt(),
                                  tooltip: 'Προσθήκη στην ουρά',
                                  style: IconButton.styleFrom(
                                    minimumSize: const Size(34, 34),
                                    padding: EdgeInsets.zero,
                                  ),
                                  icon: const Icon(Icons.playlist_add, size: 18),
                                ),
                                const SizedBox(width: 6),
                              ],
                              if (_busy)
                                IconButton.filled(
                                  onPressed: () => _client.stop(),
                                  tooltip: t('stop'),
                                  style: IconButton.styleFrom(
                                    backgroundColor: Colors.redAccent,
                                    foregroundColor: Colors.white,
                                    minimumSize: const Size(34, 34),
                                    padding: EdgeInsets.zero,
                                  ),
                                  icon: const Icon(Icons.stop_rounded, size: 18),
                                )
                              else
                                GestureDetector(
                                  onLongPress: hasText ? () => _sendPrompt() : null,
                                  child: IconButton.filled(
                                    onPressed: hasText ? () => _sendPrompt() : null,
                                    tooltip: t('send'),
                                    style: IconButton.styleFrom(
                                      backgroundColor: hasText ? cs.primary : cs.outlineVariant,
                                      foregroundColor: Colors.white,
                                      minimumSize: const Size(36, 36),
                                      padding: EdgeInsets.zero,
                                    ),
                                    icon: const Icon(Icons.arrow_upward_rounded, size: 18),
                                  ),
                                ),
                            ],
                          ),
                        ],
                      ),
                    );
                  },
                ),
              ],
            ),
          ),
        ),
      ],
    );
  }
}
