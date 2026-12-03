part of '../main.dart';

extension _ActionsExt on _AkatikitoMobileAppState {
  Future<void> _togglePcCoreSwitch(BuildContext ctx, bool enablePc) async {
    if (!enablePc) {
      _client.switchToLocalCore();
      _updateState(() {
        _pcOnline = false;
        _pcAuthExpired = false;
        _pcPollFails = 0;
        _connected = false;
        _busy = false;
        _liveSteps.clear();
        _livePhase = '';
        _engineBanner = '';
        _currentTreePath = '.';
        _lastSeq = 0;
        _messages.clear();
        _streamingText = '';
      });
      await _autoReconnectIfSaved();
      _refreshAllRealData();
      return;
    }
    if (!_hasSavedPc || _client.pcUrl.isEmpty || _client.pcSessionToken.isEmpty) {
      await _openQrScanner(ctx);
      return;
    }
    final reachable = await _client.probeBestPcUrl();
    if (!ctx.mounted) return;
    if (!reachable) {
      ScaffoldMessenger.of(ctx).showSnackBar(
        const SnackBar(content: Text('🔴 Το PC δεν απαντά (Tailscale/Wi-Fi). Βεβαιώσου ότι είναι ανοιχτό το Mobile Bridge στο PC.')),
      );
      return;
    }
    _client.usePcCore = true;
    try {
      final st = await _client.status();
      if (!ctx.mounted) return;
      if (_hasErr(st)) {
        _client.switchToLocalCore();
        ScaffoldMessenger.of(ctx).showSnackBar(
          SnackBar(content: Text('⚠️ ${st['error']}')),
        );
        return;
      }
      _updateState(() {
        _engineReady = true;
        _connected = true;
        _pcOnline = true;
        _pcAuthExpired = false;
        _pcPollFails = 0;
        _engineBanner = '';
        _currentTreePath = '.';
        _lastSeq = 0;
        _messages.clear();
      });
      _startPolling();
      _refreshAllRealData();
    } catch (e) {
      _client.switchToLocalCore();
      if (ctx.mounted) {
        ScaffoldMessenger.of(ctx).showSnackBar(SnackBar(content: Text('⚠️ PC unreachable: $e')));
      }
    }
  }

  Future<void> _pairFromUri(BuildContext ctx, String rawUri) async {
    final parsed = EngineClient.parsePairingUri(rawUri);
    if (parsed == null) {
      if (ctx.mounted) {
        ScaffoldMessenger.of(ctx).showSnackBar(const SnackBar(content: Text('⚠️ Invalid Akatikito QR code')));
      }
      return;
    }
    try {
      final res = await _client.loginToPc(
        url: parsed['url']!,
        lanUrl: parsed['lan_url'] ?? '',
        pin: parsed['pin']!,
        token: parsed['token']!,
      );
      if (!ctx.mounted) return;
      if (res['ok'] == true) {
        final prefs = await SharedPreferences.getInstance();
        await prefs.setString('pc_url', _client.pcUrl);
        await prefs.setString('pc_lan_url', _client.pcLanUrl);
        await prefs.remove('pc_session_token');
        try {
          await const FlutterSecureStorage().write(key: 'pc_session_token', value: _client.pcSessionToken);
        } catch (_) {}
        _updateState(() {
          _hasSavedPc = true;
          _engineReady = true;
          _connected = true;
          _pcOnline = true;
          _pcAuthExpired = false;
          _pcPollFails = 0;
          _engineBanner = '';
          _currentTreePath = '.';
          _lastSeq = 0;
          _messages.clear();
        });
        _startPolling();
        _refreshAllRealData();
        ScaffoldMessenger.of(ctx).showSnackBar(SnackBar(content: Text('✅ ${t('engine_pc')}')));
      } else {
        ScaffoldMessenger.of(ctx).showSnackBar(
          SnackBar(content: Text('⚠️ ${res['error'] ?? 'Login failed'}')),
        );
      }
    } catch (e) {
      if (ctx.mounted) {
        ScaffoldMessenger.of(ctx).showSnackBar(SnackBar(content: Text('⚠️ $e')));
      }
    }
  }

  Future<void> _openQrScanner(BuildContext ctx) async {
    bool scanned = false;
    final code = await Navigator.of(ctx).push<String>(
      MaterialPageRoute(
        builder: (scanCtx) => Scaffold(
          appBar: AppBar(title: Text(t('scan_qr_title'))),
          body: MobileScanner(
            onDetect: (capture) {
              if (scanned) return;
              for (final barcode in capture.barcodes) {
                final val = barcode.rawValue ?? '';
                if (val.startsWith('akatikito://pair')) {
                  scanned = true;
                  Navigator.of(scanCtx).pop(val);
                  return;
                }
              }
            },
          ),
        ),
      ),
    );
    if (code != null && code.isNotEmpty && ctx.mounted) {
      await _pairFromUri(ctx, code);
    }
  }

  Future<void> _forgetPcPairing() async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.remove('pc_url');
    await prefs.remove('pc_lan_url');
    await prefs.remove('pc_session_token');
    try {
      await const FlutterSecureStorage().delete(key: 'pc_session_token');
    } catch (_) {}
    _client.switchToLocalCore();
    _client.pcUrl = '';
    _client.pcLanUrl = '';
    _client.pcSessionToken = '';
    _updateState(() {
      _hasSavedPc = false;
      _pcOnline = false;
      _pcAuthExpired = false;
      _connected = false;
      _engineBanner = '';
      _currentTreePath = '.';
      _lastSeq = 0;
      _messages.clear();
    });
    await _autoReconnectIfSaved();
    _refreshAllRealData();
  }

  Future<void> _pickAttachment(BuildContext ctx) async {
    final choice = await showModalBottomSheet<FileType>(
      context: ctx,
      showDragHandle: true,
      builder: (sCtx) => SafeArea(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            ListTile(
              leading: const Icon(Icons.insert_drive_file_outlined),
              title: const Text('Επιλογή Αρχείου'),
              subtitle: const Text('Έγγραφα, κώδικας, PDF, κ.λπ.'),
              onTap: () => Navigator.pop(sCtx, FileType.any),
            ),
            ListTile(
              leading: const Icon(Icons.photo_library_outlined),
              title: const Text('Φωτογραφία (αυθεντική ποιότητα)'),
              subtitle: const Text('Χωρίς συμπίεση'),
              onTap: () => Navigator.pop(sCtx, FileType.image),
            ),
          ],
        ),
      ),
    );
    if (choice == null || !ctx.mounted) return;
    try {
      final result = await FilePicker.platform.pickFiles(
        type: choice,
        withData: true,
        compressionQuality: 0,
      );
      if (result == null || result.files.isEmpty) return;
      final file = result.files.first;
      if (file.bytes == null) return;
      final b64 = base64Encode(file.bytes!);
      final res = await _client.uploadAttachment(name: file.name, base64Data: b64);
      if (!ctx.mounted) return;
      if (_hasErr(res)) {
        ScaffoldMessenger.of(ctx).showSnackBar(SnackBar(content: Text('⚠️ ${res['error']}')));
      } else {
        _updateState(() => _pendingAttachments.add(res));
      }
    } catch (e) {
      if (ctx.mounted) {
        ScaffoldMessenger.of(ctx).showSnackBar(SnackBar(content: Text('⚠️ $e')));
      }
    }
  }

  Future<void> _startVoiceInput() async {
    final res = await _client.startVoiceInput(_lang);
    if (!mounted) return;
    if (res['ok'] == true) {
      final spoken = (res['text'] ?? '').toString().trim();
      if (spoken.isNotEmpty) {
        final cur = _promptCtrl.text.trim();
        _promptCtrl.text = cur.isEmpty ? spoken : '$cur $spoken';
        _promptCtrl.selection = TextSelection.fromPosition(
          TextPosition(offset: _promptCtrl.text.length),
        );
      }
    } else if (res['cancelled'] != true && _hasErr(res)) {
      _toast('⚠️ ${res['error']}');
    }
  }

  Future<void> _sendPrompt([String? overrideText]) async {
    final text = (overrideText ?? _promptCtrl.text).trim();
    if (text.isEmpty && _pendingAttachments.isEmpty) return;
    if (!_client.usePcCore && !_connected) {
      await _autoReconnectIfSaved();
      if (!mounted) return;
      if (!_connected) {
        _updateState(() => _tabIndex = 4);
        _toast('🔑 Βάλε API Key στις Ρυθμίσεις (Local) και πάτα Σύνδεση για αυτόνομη λειτουργία.');
        return;
      }
    }
    HapticFeedback.lightImpact();
    if (overrideText == null) _promptCtrl.clear();
    final atts = List<Map<String, dynamic>>.from(_pendingAttachments);
    final wasAlreadyBusy = _busy;
    _updateState(() {
      _pendingAttachments.clear();
      if (!wasAlreadyBusy) {
        _messages.add({'role': 'user', 'text': text.isEmpty ? '[📎 Attachment]' : text});
        _busy = true;
      }
      _tabIndex = 1;
    });
    _scrollChatToBottom(force: true);
    final res = await _client.sendMessageWithAttachments(text, atts);
    if (!mounted) return;
    if (res['queued'] == true) {
      _updateState(() {
        if (res['queued_messages'] is List) {
          _queuedMessages = res['queued_messages'] as List;
        }
      });
      _toast('📥 Προστέθηκε στην ουρά — θα τρέξει αμέσως μετά.');
      return;
    }
    if (_hasErr(res)) {
      _updateState(() {
        if (!wasAlreadyBusy) _busy = false;
        _messages.add({'role': 'assistant', 'text': '⚠️ ${res['error']}'});
      });
    }
  }

  Future<void> _removeQueuedMessage(String id) async {
    final res = await _client.removeQueuedMessage(id);
    if (!mounted) return;
    if (res['queued_messages'] is List) {
      _updateState(() => _queuedMessages = res['queued_messages'] as List);
    }
  }

  Future<void> _clearQueuedMessages() async {
    final res = await _client.clearQueuedMessages();
    if (!mounted) return;
    if (res['queued_messages'] is List) {
      _updateState(() => _queuedMessages = res['queued_messages'] as List);
    }
  }

  Future<void> _fetchProviderModels(BuildContext ctx) async {
    _updateState(() => _loadingModels = true);
    try {
      final res = await _client.loadModels(
        provider: _provider,
        apiKey: _apiKeyCtrl.text.trim(),
        baseUrl: _provider == 'Custom' ? _baseUrlCtrl.text.trim() : '',
      );
      if (!mounted) return;
      final fetched = ((res['models'] as List?) ?? [])
          .map((e) => e.toString())
          .where((e) => e.isNotEmpty)
          .toList();
      if (fetched.isNotEmpty) {
        _updateState(() {
          _availableModels = fetched;
          if (!_availableModels.contains(_modelCtrl.text.trim())) {
            _modelCtrl.text = _availableModels.first;
          }
        });
        if (ctx.mounted) {
          ScaffoldMessenger.of(ctx).showSnackBar(
            SnackBar(content: Text('✅ ${fetched.length} models loaded ($_provider)')),
          );
        }
      } else if (ctx.mounted) {
        ScaffoldMessenger.of(ctx).showSnackBar(
          SnackBar(content: Text('⚠️ ${res['error'] ?? 'No models returned'}')),
        );
      }
    } catch (e) {
      if (ctx.mounted) {
        ScaffoldMessenger.of(ctx).showSnackBar(SnackBar(content: Text('⚠️ $e')));
      }
    } finally {
      if (mounted) _updateState(() => _loadingModels = false);
    }
  }

  Future<void> _connectLocalProvider(BuildContext ctx) async {
    final prefs = await SharedPreferences.getInstance();
    final chosenModel = _modelCtrl.text.trim();
    final customUrl = _provider == 'Custom' ? _baseUrlCtrl.text.trim() : '';
    final enteredKey = _apiKeyCtrl.text.trim();
    await prefs.setString('provider', _provider);
    await prefs.setString('model', chosenModel);
    await prefs.setString('base_url', customUrl);
    if (enteredKey.isNotEmpty) {
      await _saveLocalApiKey(_provider, enteredKey);
    }
    final res = await _client.connectLocalProvider(
      provider: _provider,
      model: chosenModel,
      apiKey: enteredKey,
      baseUrl: customUrl,
    );
    if (!ctx.mounted) return;
    if (!_hasErr(res)) {
      _updateState(() {
        _connected = true;
        _activeModel = chosenModel;
        _engineBanner = '';
      });
      _refreshAllRealData();
    }
    final msg = _hasErr(res)
        ? '⚠️ ${res['error']}'
        : '✅ Connected: $_provider · $chosenModel';
    ScaffoldMessenger.of(ctx).showSnackBar(SnackBar(content: Text(msg)));
  }

  Future<void> _openSessionItem(BuildContext ctx, Map<String, dynamic> sess) async {
    final id = (sess['id'] ?? '').toString();
    final proj = (sess['project'] ?? '').toString();
    if (id.isEmpty) return;
    final res = await _client.openSession(id, proj);
    if (!mounted) return;
    if (_hasErr(res)) {
      if (ctx.mounted) {
        ScaffoldMessenger.of(ctx).showSnackBar(SnackBar(content: Text('⚠️ ${res['error']}')));
      }
      return;
    }
    final transcript = (res['transcript'] as List?) ?? [];
    _updateState(() {
      _messages
        ..clear()
        ..addAll(transcript.map((m) => {
              'role': (m['role'] ?? 'assistant').toString(),
              'text': (m['text'] ?? '').toString(),
              'model': (m['model'] ?? '').toString(),
            }));
      _streamingText = '';
      _liveSteps.clear();
      _lastDoneSummary = '';
      _tabIndex = 1;
    });
    if (ctx.mounted) Navigator.of(ctx).maybePop();
  }

  Future<void> _showAddAgendaDialog(BuildContext ctx) async {
    final titleCtrl = TextEditingController();
    final now = DateTime.now();
    final dateStr = '${now.year}-${now.month.toString().padLeft(2, '0')}-${now.day.toString().padLeft(2, '0')}';
    final dateCtrl = TextEditingController(text: dateStr);
    final timeCtrl = TextEditingController(text: '10:00');
    String repeat = 'none';

    final ok = await showDialog<bool>(
      context: ctx,
      builder: (dCtx) => StatefulBuilder(
        builder: (_, setDState) => AlertDialog(
          title: Text(t('agenda_add_title')),
          content: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              TextField(controller: titleCtrl, decoration: InputDecoration(hintText: t('agenda_title_hint'))),
              const SizedBox(height: 8),
              Row(
                children: [
                  Expanded(child: TextField(controller: dateCtrl, decoration: const InputDecoration(labelText: 'YYYY-MM-DD'))),
                  const SizedBox(width: 8),
                  SizedBox(width: 90, child: TextField(controller: timeCtrl, decoration: const InputDecoration(labelText: 'HH:MM'))),
                ],
              ),
              const SizedBox(height: 8),
              DropdownButtonFormField<String>(
                value: repeat,
                items: const [
                  DropdownMenuItem(value: 'none', child: Text('Once')),
                  DropdownMenuItem(value: 'daily', child: Text('Daily')),
                  DropdownMenuItem(value: 'weekly', child: Text('Weekly')),
                  DropdownMenuItem(value: 'monthly', child: Text('Monthly')),
                ],
                onChanged: (v) {
                  if (v != null) setDState(() => repeat = v);
                },
              ),
            ],
          ),
          actions: [
            TextButton(onPressed: () => Navigator.pop(dCtx, false), child: Text(t('deny'))),
            FilledButton(onPressed: () => Navigator.pop(dCtx, true), child: Text(t('add'))),
          ],
        ),
      ),
    );
    if (ok == true && titleCtrl.text.trim().isNotEmpty) {
      await _client.agendaAdd(
        title: titleCtrl.text.trim(),
        date: dateCtrl.text.trim(),
        time: timeCtrl.text.trim(),
        repeat: repeat,
      );
      await _refreshAgenda();
    }
    Future<void>.delayed(const Duration(milliseconds: 350), () {
      titleCtrl.dispose();
      dateCtrl.dispose();
      timeCtrl.dispose();
    });
  }

  Future<void> _openFilePreview(BuildContext ctx, String path) async {
    final res = await _client.openFile(path);
    if (!ctx.mounted) return;
    if (_hasErr(res)) {
      ScaffoldMessenger.of(ctx).showSnackBar(SnackBar(content: Text('⚠️ ${res['error']}')));
      return;
    }
    showModalBottomSheet<void>(
      context: ctx,
      isScrollControlled: true,
      builder: (bCtx) => DraggableScrollableSheet(
        expand: false,
        initialChildSize: 0.75,
        builder: (_, scrollCtrl) => Padding(
          padding: const EdgeInsets.all(16),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(path, style: Theme.of(bCtx).textTheme.titleMedium),
              const Divider(),
              Expanded(
                child: res['kind'] == 'image' && (res['data_uri'] ?? '').toString().contains(',')
                    ? InteractiveViewer(
                        child: Image.memory(base64Decode(res['data_uri'].toString().split(',').last)),
                      )
                    : res['kind'] == 'csv' && res['headers'] is List
                        ? SingleChildScrollView(
                            controller: scrollCtrl,
                            scrollDirection: Axis.horizontal,
                            child: DataTable(
                              columns: (res['headers'] as List)
                                  .map((h) => DataColumn(label: Text(h.toString(), style: const TextStyle(fontWeight: FontWeight.bold))))
                                  .toList(),
                              rows: ((res['rows'] as List?) ?? [])
                                  .take(100)
                                  .map((r) => DataRow(
                                        cells: List.generate(
                                          (res['headers'] as List).length,
                                          (i) => DataCell(Text(i < (r as List).length ? r[i].toString() : '')),
                                        ),
                                      ))
                                  .toList(),
                            ),
                          )
                        : SingleChildScrollView(
                            controller: scrollCtrl,
                            child: SelectableText(
                              (res['text'] ?? '').toString(),
                              style: const TextStyle(fontFamily: 'monospace', fontSize: 12.5),
                            ),
                          ),
              ),
            ],
          ),
        ),
      ),
    );
  }

  Future<void> _runDocSearch() async {
    final q = _docSearchCtrl.text.trim();
    if (q.isEmpty) return;
    final res = await _client.searchDocs(q);
    if (!mounted) return;
    _updateState(() => _docResults = (res['results'] as List?) ?? []);
  }
}
