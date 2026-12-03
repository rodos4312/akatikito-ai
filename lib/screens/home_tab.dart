part of '../main.dart';

extension _HomeTabExt on _AkatikitoMobileAppState {
  Widget _buildHomeTab(BuildContext ctx) {
    final cs = Theme.of(ctx).colorScheme;
    final isPc = _client.usePcCore;
    final shownModel = _activeModel.isNotEmpty ? _activeModel : _modelCtrl.text.trim();
    final execTitle = isPc ? 'Εκτέλεση στο PC' : 'Εκτέλεση στο κινητό';
    final execSub = isPc
        ? (_client.pcUrl.contains('100.')
            ? 'PC Bridge · Tailscale'
            : 'PC Bridge · Wi-Fi LAN')
        : (shownModel.isNotEmpty ? '$_provider · $shownModel' : _provider);
    final agentOk = isPc ? _pcOnline : _connected;
    final agentLabel = isPc
        ? (_pcOnline ? 'Agent: Έτοιμο (πυρήνας PC)' : 'Agent: Το PC είναι εκτός σύνδεσης')
        : (_connected
            ? 'Agent: Έτοιμο (τοπικός πυρήνας Akatikito)'
            : 'Agent: Χρειάζεται API Key (Ρυθμίσεις → Local)');
    final pcLabel = !_hasSavedPc
        ? 'PC: Χρειάζεται σύζευξη (QR)'
        : (_pcOnline
            ? 'PC: Συνδεδεμένο · Ενεργό'
            : (isPc ? 'PC: Εκτός σύνδεσης' : 'PC: Διαθέσιμο για εναλλαγή'));

    return RefreshIndicator(
      onRefresh: _refreshAllRealData,
      child: ListView(
        padding: const EdgeInsets.fromLTRB(16, 14, 16, 24),
        children: [
          // 1. Execution Status Panel (MEU-style card in Akatikito blue)
          Container(
            key: const ValueKey('akatikito-home-status'),
            padding: const EdgeInsets.all(16),
            decoration: BoxDecoration(
              color: cs.surfaceContainerHighest,
              borderRadius: BorderRadius.circular(14),
              border: Border.all(color: cs.outlineVariant, width: 1),
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    Container(
                      width: 38,
                      height: 38,
                      alignment: Alignment.center,
                      decoration: BoxDecoration(
                        color: cs.primary,
                        borderRadius: BorderRadius.circular(10),
                      ),
                      child: const Text(
                        'A',
                        style: TextStyle(
                          color: Colors.white,
                          fontWeight: FontWeight.w700,
                          fontSize: 18,
                        ),
                      ),
                    ),
                    const SizedBox(width: 12),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            execTitle,
                            style: TextStyle(
                              fontSize: 16,
                              fontWeight: FontWeight.w600,
                              color: cs.onSurface,
                            ),
                          ),
                          Text(
                            execSub,
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: TextStyle(fontSize: 12.5, color: cs.onSurfaceVariant),
                          ),
                        ],
                      ),
                    ),
                    IconButton(
                      tooltip: isPc ? 'Εναλλαγή σε Κινητό' : 'Εναλλαγή σε PC',
                      onPressed: () => _togglePcCoreSwitch(ctx, !isPc),
                      style: IconButton.styleFrom(
                        side: BorderSide(color: cs.outlineVariant),
                        minimumSize: const Size(44, 44),
                      ),
                      icon: Icon(Icons.swap_horiz_rounded, color: cs.primary),
                    ),
                  ],
                ),
                const SizedBox(height: 12),
                _homeStatusRow(
                  ctx,
                  icon: Icons.circle,
                  iconSize: 10,
                  color: agentOk ? Colors.greenAccent.shade400 : Colors.amberAccent.shade400,
                  label: agentLabel,
                ),
                const SizedBox(height: 6),
                _homeStatusRow(
                  ctx,
                  icon: Icons.desktop_windows_outlined,
                  iconSize: 15,
                  color: _pcOnline ? Colors.greenAccent.shade400 : cs.onSurfaceVariant,
                  label: pcLabel,
                ),
                const SizedBox(height: 8),
                Text(
                  isPc
                      ? 'Οι συνομιλίες, τα εργαλεία και τα αρχεία εκτελούνται στον υπολογιστή σου.'
                      : 'Οι συνομιλίες και τα εργαλεία τρέχουν απευθείας στο κινητό χωρίς να χρειάζεται το PC.',
                  style: TextStyle(fontSize: 12.5, color: cs.onSurfaceVariant),
                ),
                if (!isPc && !_connected) ...[
                  const SizedBox(height: 10),
                  FilledButton.tonalIcon(
                    onPressed: () => _updateState(() => _tabIndex = 4),
                    icon: const Icon(Icons.key_outlined, size: 18),
                    label: const Text('Ρύθμιση API Key (Αυτόνομο Κινητό)'),
                  ),
                ],
              ],
            ),
          ),
          const SizedBox(height: 14),

          // 2. MEU-style 2x3 Action Tiles Grid
          ValueListenableBuilder<List<TransferItem>>(
            valueListenable: _transferManager.transfers,
            builder: (context, items, _) {
              final activeTransfers = items.where((t) => t.isActive || t.isQueued).length;
              return LayoutBuilder(
                builder: (context, constraints) {
                  final columns = constraints.maxWidth >= 600
                      ? 3
                      : constraints.maxWidth < 280
                          ? 1
                          : 2;
                  const gap = 12.0;
                  final tileWidth =
                      (constraints.maxWidth - (columns - 1) * gap) / columns;

                  final tiles = <({
                    String id,
                    IconData icon,
                    String label,
                    String badge,
                    VoidCallback onTap,
                  })>[
                    (
                      id: 'chat',
                      icon: Icons.chat_bubble_outline_rounded,
                      label: 'Συνομιλία',
                      badge: _busy ? '●' : '',
                      onTap: () => _updateState(() => _tabIndex = 1),
                    ),
                    (
                      id: 'files',
                      icon: Icons.folder_outlined,
                      label: 'Αρχεία',
                      badge: '',
                      onTap: () {
                        _updateState(() => _tabIndex = 2);
                        if (_client.usePcCore) {
                          _refreshPcProjects().then((_) => _refreshTree(_currentTreePath));
                        } else {
                          _refreshTree(_currentTreePath);
                        }
                      },
                    ),
                    (
                      id: 'transfers',
                      icon: Icons.sync_alt_rounded,
                      label: 'Μεταφορές',
                      badge: activeTransfers > 0 ? '$activeTransfers' : '',
                      onTap: () => _openTransfersScreen(ctx),
                    ),
                    (
                      id: 'tasks',
                      icon: Icons.task_alt_rounded,
                      label: 'Εργασίες',
                      badge: _approvals.isNotEmpty ? '${_approvals.length}' : '',
                      onTap: () {
                        _updateState(() => _tabIndex = 3);
                        _refreshAgenda();
                      },
                    ),
                    (
                      id: 'history',
                      icon: Icons.history_rounded,
                      label: 'Συνομιλίες',
                      badge: _sessions.isNotEmpty ? '${_sessions.length}' : '',
                      onTap: () {
                        _refreshSessionsAndRoutines();
                        _scaffoldKey.currentState?.openDrawer();
                      },
                    ),
                    (
                      id: 'tools',
                      icon: Icons.grid_view_rounded,
                      label: 'Εργαλεία',
                      badge: '',
                      onTap: () => _openToolsHubSheet(ctx),
                    ),
                  ];

                  return Wrap(
                    spacing: gap,
                    runSpacing: gap,
                    children: [
                      for (final tile in tiles)
                        SizedBox(
                          width: tileWidth,
                          child: _HomeActionTile(
                            key: ValueKey('akatikito-home-${tile.id}'),
                            icon: tile.icon,
                            label: tile.label,
                            badge: tile.badge,
                            onTap: tile.onTap,
                          ),
                        ),
                    ],
                  );
                },
              );
            },
          ),
        ],
      ),
    );
  }

  Widget _homeStatusRow(
    BuildContext ctx, {
    required IconData icon,
    required double iconSize,
    required Color color,
    required String label,
  }) {
    final cs = Theme.of(ctx).colorScheme;
    return Row(
      children: [
        SizedBox(
          width: 18,
          child: Center(child: Icon(icon, size: iconSize, color: color)),
        ),
        const SizedBox(width: 8),
        Expanded(
          child: Text(
            label,
            style: TextStyle(fontSize: 13.5, color: cs.onSurface),
          ),
        ),
      ],
    );
  }

  void _openToolsHubSheet(BuildContext ctx) {
    showModalBottomSheet<void>(
      context: ctx,
      showDragHandle: true,
      builder: (sCtx) => SafeArea(
        child: ListView(
          shrinkWrap: true,
          padding: const EdgeInsets.fromLTRB(16, 4, 16, 18),
          children: [
            Text('Εργαλεία & Ρυθμίσεις', style: Theme.of(sCtx).textTheme.titleMedium),
            const SizedBox(height: 8),
            ListTile(
              leading: const Icon(Icons.psychology_outlined),
              title: const Text('Μνήμη & Skills (Brain)'),
              subtitle: const Text('Προτάσεις μνήμης και ενεργά skills του agent'),
              onTap: () {
                Navigator.pop(sCtx);
                _refreshLearning();
                Navigator.of(ctx).push(
                  MaterialPageRoute<void>(
                    builder: (_) => Scaffold(
                      appBar: AppBar(title: Text(t('tab_brain'))),
                      body: ValueListenableBuilder<int>(
                        valueListenable: _dataRevision,
                        builder: (bCtx, _, __) => _buildBrainTab(bCtx),
                      ),
                    ),
                  ),
                );
              },
            ),
            ListTile(
              leading: const Icon(Icons.sync_alt_rounded),
              title: const Text('Μεταφορές Αρχείων (Κινητό ↔ PC)'),
              subtitle: const Text('Ουρά μεταφορών, Φωτό/Βίντεο χωρίς συμπίεση & ZIP'),
              onTap: () {
                Navigator.pop(sCtx);
                _openTransfersScreen(ctx);
              },
            ),
            ListTile(
              leading: const Icon(Icons.qr_code_scanner),
              title: const Text('Σύζευξη PC (QR Code)'),
              subtitle: const Text('Σύνδεση μέσω Tailscale ή Wi-Fi LAN'),
              onTap: () {
                Navigator.pop(sCtx);
                _openQrScanner(ctx);
              },
            ),
            ListTile(
              leading: const Icon(Icons.settings_outlined),
              title: const Text('Ρυθμίσεις (API Keys, Μοντέλα, Smart Routing)'),
              onTap: () {
                Navigator.pop(sCtx);
                _updateState(() => _tabIndex = 4);
              },
            ),
          ],
        ),
      ),
    );
  }
}

class _HomeActionTile extends StatelessWidget {
  const _HomeActionTile({
    required this.icon,
    required this.label,
    required this.onTap,
    this.badge = '',
    super.key,
  });

  final IconData icon;
  final String label;
  final String badge;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final cs = Theme.of(context).colorScheme;
    return Semantics(
      button: true,
      child: Material(
        color: cs.surfaceContainerHighest,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(14),
          side: BorderSide(color: cs.outlineVariant, width: 1),
        ),
        clipBehavior: Clip.antiAlias,
        child: InkWell(
          onTap: onTap,
          child: ConstrainedBox(
            constraints: const BoxConstraints(minHeight: 100),
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.start,
                mainAxisAlignment: MainAxisAlignment.spaceBetween,
                children: [
                  Row(
                    mainAxisAlignment: MainAxisAlignment.spaceBetween,
                    children: [
                      Icon(icon, color: cs.primary, size: 26),
                      if (badge.isNotEmpty)
                        Container(
                          padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 2),
                          decoration: BoxDecoration(
                            color: cs.primary.withOpacity(0.16),
                            borderRadius: BorderRadius.circular(999),
                          ),
                          child: Text(
                            badge,
                            style: TextStyle(
                              fontSize: 11,
                              fontWeight: FontWeight.w700,
                              color: cs.primary,
                            ),
                          ),
                        ),
                    ],
                  ),
                  const SizedBox(height: 14),
                  Text(
                    label,
                    style: TextStyle(
                      fontSize: 16,
                      fontWeight: FontWeight.w500,
                      color: cs.onSurface,
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}
