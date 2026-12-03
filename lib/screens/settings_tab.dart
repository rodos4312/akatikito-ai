part of '../main.dart';

extension _SettingsTabExt on _AkatikitoMobileAppState {
  Widget _buildSettingsTab(BuildContext ctx) {
    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        DropdownButtonFormField<String>(
          value: _lang,
          decoration: InputDecoration(labelText: t('language'), border: const OutlineInputBorder()),
          items: MobileStrings.languages.entries
              .map((e) => DropdownMenuItem(value: e.key, child: Text(e.value)))
              .toList(),
          onChanged: (v) {
            if (v != null) _setLang(v);
          },
        ),
        const SizedBox(height: 16),
        Card(
          child: Padding(
            padding: const EdgeInsets.all(14),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Text(t('pc_login_title'), style: Theme.of(ctx).textTheme.titleMedium),
                const SizedBox(height: 4),
                Text(t('pc_login_sub'), style: Theme.of(ctx).textTheme.bodySmall),
                const SizedBox(height: 12),
                FilledButton.icon(
                  onPressed: () => _openQrScanner(ctx),
                  icon: const Icon(Icons.qr_code_scanner),
                  label: Text(t('scan_qr_btn')),
                ),
                if (_hasSavedPc) ...[
                  const SizedBox(height: 10),
                  SwitchListTile(
                    contentPadding: EdgeInsets.zero,
                    title: Text(_client.usePcCore ? t('engine_pc') : t('pc_saved')),
                    subtitle: Text(_client.pcUrl, style: const TextStyle(fontSize: 11)),
                    value: _client.usePcCore,
                    onChanged: (v) => _togglePcCoreSwitch(ctx, v),
                  ),
                  TextButton.icon(
                    onPressed: _forgetPcPairing,
                    icon: const Icon(Icons.link_off, size: 18),
                    label: Text(t('pc_forget')),
                  ),
                ],
                ExpansionTile(
                  tilePadding: EdgeInsets.zero,
                  title: Text(t('pc_pair_uri'), style: const TextStyle(fontSize: 12.5)),
                  children: [
                    TextField(
                      controller: _pairUriCtrl,
                      decoration: const InputDecoration(hintText: 'akatikito://pair?...', border: OutlineInputBorder()),
                    ),
                    const SizedBox(height: 8),
                    OutlinedButton(
                      onPressed: () => _pairFromUri(ctx, _pairUriCtrl.text),
                      child: Text(t('pc_connect_btn')),
                    ),
                  ],
                ),
              ],
            ),
          ),
        ),
        const SizedBox(height: 16),
        Card(
          child: Padding(
            padding: const EdgeInsets.all(14),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Text(t('engine_local'), style: Theme.of(ctx).textTheme.titleMedium),
                const SizedBox(height: 12),
                DropdownButtonFormField<String>(
                  value: _providers.contains(_provider) ? _provider : _providers.first,
                  decoration: InputDecoration(labelText: t('provider'), border: const OutlineInputBorder()),
                  items: _providers.map((p) => DropdownMenuItem(value: p, child: Text(p))).toList(),
                  onChanged: (v) async {
                    if (v != null) {
                      final sugg = List<String>.from(_suggestedModels[v] ?? []);
                      final savedKey = await _readSavedLocalApiKey(v);
                      _updateState(() {
                        _provider = v;
                        _availableModels = sugg;
                        _modelCtrl.text = sugg.isNotEmpty ? sugg.first : '';
                        _apiKeyCtrl.text = savedKey;
                      });
                    }
                  },
                ),
                if (_provider == 'Custom') ...[
                  const SizedBox(height: 10),
                  TextField(
                    controller: _baseUrlCtrl,
                    decoration: const InputDecoration(labelText: 'Base URL (https://.../v1)', border: OutlineInputBorder()),
                  ),
                ],
                const SizedBox(height: 10),
                TextField(
                  controller: _apiKeyCtrl,
                  obscureText: true,
                  decoration: InputDecoration(labelText: t('api_key'), border: const OutlineInputBorder()),
                ),
                if (_client.usePcCore) ...[
                  const SizedBox(height: 10),
                  Container(
                    padding: const EdgeInsets.all(10),
                    decoration: BoxDecoration(
                      color: Theme.of(ctx).colorScheme.secondaryContainer,
                      borderRadius: BorderRadius.circular(8),
                    ),
                    child: const Text('💻 Ενεργή λειτουργία PC — χρησιμοποιείται ο πάροχος και τα μοντέλα του υπολογιστή.'),
                  ),
                ] else ...[
                  const SizedBox(height: 10),
                  OutlinedButton.icon(
                    onPressed: _loadingModels ? null : () => _fetchProviderModels(ctx),
                    icon: _loadingModels
                        ? const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2))
                        : const Icon(Icons.refresh),
                    label: Text(_loadingModels ? 'Loading…' : '🔄 Detect / Load Models'),
                  ),
                ],
                const SizedBox(height: 10),
                if (_availableModels.isNotEmpty)
                  DropdownButtonFormField<String>(
                    value: _availableModels.contains(_modelCtrl.text) ? _modelCtrl.text : _availableModels.first,
                    isExpanded: true,
                    decoration: InputDecoration(labelText: t('model'), border: const OutlineInputBorder()),
                    items: _availableModels
                        .map((m) => DropdownMenuItem(value: m, child: Text(m, overflow: TextOverflow.ellipsis)))
                        .toList(),
                    onChanged: (v) {
                      if (v != null) _updateState(() => _modelCtrl.text = v);
                    },
                  )
                else
                  TextField(
                    controller: _modelCtrl,
                    decoration: InputDecoration(labelText: t('model'), border: const OutlineInputBorder()),
                  ),
                if (!_client.usePcCore) ...[
                  const SizedBox(height: 12),
                  FilledButton(
                    onPressed: () => _connectLocalProvider(ctx),
                    child: Text(t('connect')),
                  ),
                ],
              ],
            ),
          ),
        ),
        const SizedBox(height: 16),
        Card(
          child: Padding(
            padding: const EdgeInsets.all(14),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Text('⚡🧠 Smart Model Routing (Auto)', style: Theme.of(ctx).textTheme.titleMedium),
                const SizedBox(height: 4),
                const Text(
                  'Όρισε Πάροχο + Μοντέλο για απλές εργασίες (π.χ. GLM / Gemini Flash) και για δύσκολες / reasoning (π.χ. DeepSeek Pro / Claude).',
                  style: TextStyle(fontSize: 12),
                ),
                const SizedBox(height: 12),
                DropdownButtonFormField<String>(
                  value: (_fastProvider.isEmpty || _providers.contains(_fastProvider)) ? _fastProvider : '',
                  isExpanded: true,
                  decoration: const InputDecoration(
                    labelText: '⚡ Πάροχος Απλών Εργασιών',
                    border: OutlineInputBorder(),
                    isDense: true,
                  ),
                  items: [
                    const DropdownMenuItem(value: '', child: Text('(Ίδιος με ενεργό)')),
                    ..._providers.where((p) => p != 'Custom').map((p) => DropdownMenuItem(value: p, child: Text(p))),
                  ],
                  onChanged: (v) => _updateState(() => _fastProvider = v ?? ''),
                ),
                const SizedBox(height: 8),
                TextField(
                  controller: _fastModelCtrl,
                  decoration: const InputDecoration(
                    labelText: '⚡ Μοντέλο Απλών Εργασιών',
                    hintText: 'π.χ. glm-4.5-air / gemini-2.5-flash / deepseek-chat',
                    border: OutlineInputBorder(),
                    isDense: true,
                  ),
                ),
                const SizedBox(height: 12),
                DropdownButtonFormField<String>(
                  value: (_smartProvider.isEmpty || _providers.contains(_smartProvider)) ? _smartProvider : '',
                  isExpanded: true,
                  decoration: const InputDecoration(
                    labelText: '🧠 Πάροχος Δύσκολων / Reasoning',
                    border: OutlineInputBorder(),
                    isDense: true,
                  ),
                  items: [
                    const DropdownMenuItem(value: '', child: Text('(Ίδιος με ενεργό)')),
                    ..._providers.where((p) => p != 'Custom').map((p) => DropdownMenuItem(value: p, child: Text(p))),
                  ],
                  onChanged: (v) => _updateState(() => _smartProvider = v ?? ''),
                ),
                const SizedBox(height: 8),
                TextField(
                  controller: _smartModelCtrl,
                  decoration: const InputDecoration(
                    labelText: '🧠 Μοντέλο Δύσκολων / Reasoning',
                    hintText: 'π.χ. deepseek-reasoner / gemini-2.5-pro / claude-sonnet-4',
                    border: OutlineInputBorder(),
                    isDense: true,
                  ),
                ),
                const SizedBox(height: 12),
                FilledButton.tonal(
                  onPressed: _saveSmartRouting,
                  child: const Text('💾 Αποθήκευση Smart Routing'),
                ),
              ],
            ),
          ),
        ),
      ],
    );
  }
}
