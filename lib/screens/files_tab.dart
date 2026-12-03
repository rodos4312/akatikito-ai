part of '../main.dart';

extension _FilesTabExt on _AkatikitoMobileAppState {
  Widget _buildFilesTab(BuildContext ctx) {
    final parentPath = _currentTreePath == '.' || !_currentTreePath.contains('/')
        ? '.'
        : _currentTreePath.substring(0, _currentTreePath.lastIndexOf('/'));
    final isPc = _client.usePcCore;
    return RefreshIndicator(
      onRefresh: () async {
        if (isPc) await _refreshPcProjects();
        await _refreshTree(_currentTreePath);
      },
      child: ListView(
        padding: const EdgeInsets.all(14),
        children: [
          Card(
            child: Padding(
              padding: const EdgeInsets.all(10),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Row(
                    children: [
                      Icon(isPc ? Icons.computer : Icons.smartphone, size: 18),
                      const SizedBox(width: 8),
                      Expanded(
                        child: Text(
                          isPc ? '💻 PC Workspace' : '📱 Έργα Κινητού (Local Agent)',
                          style: Theme.of(ctx).textTheme.titleSmall,
                        ),
                      ),
                      if (_transferBusy)
                        const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2))
                      else
                        IconButton(
                          tooltip: 'Ανανέωση φακέλου',
                          icon: const Icon(Icons.refresh, size: 20),
                          onPressed: () async {
                            if (isPc) await _refreshPcProjects();
                            await _refreshTree('.');
                          },
                        ),
                    ],
                  ),
                  const SizedBox(height: 8),
                  if (isPc && _pcRecentProjects.isNotEmpty) ...[
                    DropdownButtonFormField<String>(
                      value: _pcRecentProjects.contains(_pcCurrentProject) ? _pcCurrentProject : _pcRecentProjects.first,
                      isExpanded: true,
                      decoration: const InputDecoration(
                        labelText: '📁 Ενεργό Project PC',
                        border: OutlineInputBorder(),
                        isDense: true,
                      ),
                      items: _pcRecentProjects
                          .map((p) {
                            final norm = p.replaceAll('\\', '/').replaceAll(RegExp(r'/+$'), '');
                            final label = norm.contains('/') ? norm.split('/').last : norm;
                            return DropdownMenuItem(
                              value: p,
                              child: Text('📁 $label', overflow: TextOverflow.ellipsis, style: const TextStyle(fontSize: 13)),
                            );
                          })
                          .toList(),
                      onChanged: (v) {
                        if (v != null && v != _pcCurrentProject) _switchPcProject(v);
                      },
                    ),
                    const SizedBox(height: 8),
                  ],
                  Wrap(
                    spacing: 8,
                    runSpacing: 6,
                    children: [
                      if (!isPc)
                        OutlinedButton.icon(
                          onPressed: _transferBusy ? null : () => _createLocalProjectFolder(ctx),
                          icon: const Icon(Icons.create_new_folder_outlined, size: 18),
                          label: const Text('Νέο Έργο'),
                        ),
                      if (_client.hasPcConnection)
                        FilledButton.tonalIcon(
                          onPressed: _transferBusy ? null : _pickAndUploadToPc,
                          icon: const Icon(Icons.upload_file_outlined, size: 18),
                          label: const Text('Αποστολή στο PC'),
                        ),
                      if (isPc)
                        OutlinedButton.icon(
                          onPressed: _transferBusy ? null : () => _downloadPcFileToPhone(_currentTreePath, isFolderZip: true),
                          icon: const Icon(Icons.folder_zip_outlined, size: 18),
                          label: const Text('Λήψη Φακέλου (.zip)'),
                        ),
                    ],
                  ),
                  if (_transferBusy) ...[
                    const SizedBox(height: 8),
                    LinearProgressIndicator(value: _transferProgress, minHeight: 4),
                    if (_transferLabel.isNotEmpty)
                      Padding(
                        padding: const EdgeInsets.only(top: 4),
                        child: Text(_transferLabel, style: Theme.of(ctx).textTheme.bodySmall),
                      ),
                  ],
                  if (!_transferBusy && _lastDownloadUri.isNotEmpty) ...[
                    const SizedBox(height: 8),
                    Row(
                      children: [
                        Expanded(
                          child: Text(
                            '✅ $_lastDownloadName',
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: Theme.of(ctx).textTheme.bodySmall,
                          ),
                        ),
                        TextButton.icon(
                          onPressed: () => _openLastDownload(share: false),
                          icon: const Icon(Icons.open_in_new, size: 16),
                          label: const Text('Άνοιγμα'),
                        ),
                        IconButton(
                          tooltip: 'Κοινοποίηση',
                          icon: const Icon(Icons.share_outlined, size: 18),
                          onPressed: () => _openLastDownload(share: true),
                        ),
                      ],
                    ),
                  ],
                ],
              ),
            ),
          ),
          const SizedBox(height: 8),
          Row(
            children: [
              Expanded(
                child: TextField(
                  controller: _docSearchCtrl,
                  decoration: InputDecoration(
                    hintText: t('doc_search_hint'),
                    border: const OutlineInputBorder(),
                    isDense: true,
                  ),
                  onSubmitted: (_) => _runDocSearch(),
                ),
              ),
              const SizedBox(width: 8),
              FilledButton(onPressed: _runDocSearch, child: Text(t('search'))),
            ],
          ),
          if (_treeError.isNotEmpty) ...[
            const SizedBox(height: 8),
            Card(
              color: Theme.of(ctx).colorScheme.errorContainer,
              child: Padding(
                padding: const EdgeInsets.all(10),
                child: Text('⚠️ $_treeError', style: TextStyle(color: Theme.of(ctx).colorScheme.onErrorContainer)),
              ),
            ),
          ],
          if (_docResults.isNotEmpty) ...[
            const SizedBox(height: 10),
            for (final r in _docResults)
              Card(
                child: ListTile(
                  leading: const Icon(Icons.find_in_page_outlined),
                  title: Text((r['path'] ?? '').toString()),
                  subtitle: Text((r['snippet'] ?? '').toString(), maxLines: 2, overflow: TextOverflow.ellipsis),
                  onTap: () => _openFilePreview(ctx, (r['path'] ?? '').toString()),
                ),
              ),
          ],
          const SizedBox(height: 10),
          if (_currentTreePath != '.')
            ListTile(
              leading: const Icon(Icons.arrow_upward),
              title: Text(t('folder_up')),
              subtitle: Text(_currentTreePath),
              onTap: () => _refreshTree(parentPath),
            ),
          if (_treeEntries.isEmpty && _treeError.isEmpty)
            Padding(
              padding: const EdgeInsets.symmetric(vertical: 24),
              child: Center(
                child: Text(
                  isPc
                      ? 'Ο φάκελος του PC είναι κενός. Διάλεξε άλλο Project από πάνω.'
                      : 'Δεν υπάρχουν ακόμα έργα στον φάκελο του κινητού. Ζήτα από τον Ακατίκητο να φτιάξει ένα αρχείο ή πάτα «Νέο Έργο».',
                  textAlign: TextAlign.center,
                  style: Theme.of(ctx).textTheme.bodySmall,
                ),
              ),
            ),
          for (final entry in _treeEntries)
            ListTile(
              leading: Icon(entry['type'] == 'dir' ? Icons.folder : Icons.insert_drive_file_outlined),
              title: Text((entry['name'] ?? '').toString()),
              subtitle: Text((entry['path'] ?? '').toString()),
              trailing: isPc
                  ? IconButton(
                      tooltip: entry['type'] == 'dir' ? 'Λήψη φακέλου (.zip)' : 'Λήψη στο κινητό',
                      icon: Icon(entry['type'] == 'dir' ? Icons.folder_zip_outlined : Icons.download_outlined),
                      onPressed: _transferBusy
                          ? null
                          : () => _downloadPcFileToPhone(
                                (entry['path'] ?? '').toString(),
                                isFolderZip: entry['type'] == 'dir',
                              ),
                    )
                  : (_client.hasPcConnection
                      ? IconButton(
                          tooltip: 'Αντιγραφή στο PC',
                          icon: const Icon(Icons.drive_file_move_outlined),
                          onPressed: _transferBusy ? null : () => _copyLocalEntryToPc(entry as Map),
                        )
                      : null),
              onTap: () {
                final p = (entry['path'] ?? '').toString();
                if (entry['type'] == 'dir') {
                  _refreshTree(p);
                } else {
                  _openFilePreview(ctx, p);
                }
              },
            ),
        ],
      ),
    );
  }

}
