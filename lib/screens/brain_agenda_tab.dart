part of '../main.dart';

extension _BrainAgendaTabExt on _AkatikitoMobileAppState {
  Widget _buildAgendaTab(BuildContext ctx) {
    return Scaffold(
      floatingActionButton: FloatingActionButton.extended(
        onPressed: () => _showAddAgendaDialog(ctx),
        icon: const Icon(Icons.add),
        label: Text(t('add')),
      ),
      body: RefreshIndicator(
        onRefresh: _refreshAgenda,
        child: _agendaTasks.isEmpty
            ? ListView(
                children: [
                  const SizedBox(height: 80),
                  Center(child: Text(t('agenda_empty'), style: Theme.of(ctx).textTheme.bodyMedium)),
                ],
              )
            : ListView.builder(
                padding: const EdgeInsets.fromLTRB(12, 12, 12, 80),
                itemCount: _agendaTasks.length,
                itemBuilder: (_, i) {
                  final task = Map<String, dynamic>.from(_agendaTasks[i] as Map);
                  final done = task['done'] == true;
                  return Card(
                    child: CheckboxListTile(
                      value: done,
                      title: Text(
                        (task['title'] ?? '').toString(),
                        style: TextStyle(decoration: done ? TextDecoration.lineThrough : null),
                      ),
                      subtitle: Text('${task['date'] ?? ''} ${task['time'] ?? ''} · ${task['repeat'] ?? 'none'}'),
                      secondary: IconButton(
                        icon: const Icon(Icons.delete_outline),
                        onPressed: () async {
                          await _client.agendaDelete((task['id'] ?? '').toString());
                          _refreshAgenda();
                        },
                      ),
                      onChanged: (val) async {
                        await _client.agendaToggle((task['id'] ?? '').toString(), val == true);
                        _refreshAgenda();
                      },
                    ),
                  );
                },
              ),
      ),
    );
  }

  Future<void> _openImportSkillDialog(BuildContext ctx) async {
    final mdCtrl = TextEditingController();
    final ok = await showDialog<bool>(
      context: ctx,
      builder: (dCtx) => AlertDialog(
        title: const Text('📥 Εισαγωγή SKILL.md'),
        content: SizedBox(
          width: double.maxFinite,
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              const Text(
                'Επικόλλησε κείμενο SKILL.md (Hermes / Claude / Cursor) ή διάλεξε αρχείο .md.',
                style: TextStyle(fontSize: 12),
              ),
              const SizedBox(height: 8),
              OutlinedButton.icon(
                onPressed: () async {
                  final picked = await FilePicker.platform.pickFiles(
                    type: FileType.custom,
                    allowedExtensions: ['md', 'txt'],
                  );
                  if (picked != null && picked.files.isNotEmpty && picked.files.first.path != null) {
                    final txt = await File(picked.files.first.path!).readAsString();
                    mdCtrl.text = txt;
                  }
                },
                icon: const Icon(Icons.folder_open, size: 18),
                label: const Text('Επιλογή αρχείου .md'),
              ),
              const SizedBox(height: 8),
              TextField(
                controller: mdCtrl,
                minLines: 4,
                maxLines: 8,
                decoration: const InputDecoration(
                  hintText: '---\nname: my-skill\ndescription: ...\n---\n1. ...',
                  border: OutlineInputBorder(),
                ),
              ),
            ],
          ),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(dCtx, false), child: const Text('Άκυρο')),
          FilledButton(onPressed: () => Navigator.pop(dCtx, true), child: const Text('Εισαγωγή')),
        ],
      ),
    );
    final raw = mdCtrl.text.trim();
    Future<void>.delayed(const Duration(milliseconds: 350), mdCtrl.dispose);
    if (ok != true || raw.isEmpty) return;
    final res = await _client.learningAction({
      'action': 'skill_import',
      'project': _learningProject,
      'markdown': raw,
      'scope': 'user',
    });
    if (!mounted) return;
    if (_hasErr(res)) {
      _toast('⚠️ ${res['error']}');
    } else {
      _toast('✅ ${res['note'] ?? 'Εισήχθη το skill!'}');
      _refreshLearning();
    }
  }

  Widget _buildBrainTab(BuildContext ctx) {
    final customSkills = _skillsCatalog.where((s) => (s['source'] ?? '') != 'builtin').toList();
    final builtinSkills = _skillsCatalog.where((s) => (s['source'] ?? '') == 'builtin').toList();
    return RefreshIndicator(
      onRefresh: _refreshLearning,
      child: ListView(
        padding: const EdgeInsets.all(14),
        children: [
          if (_memoryProposals.isNotEmpty) ...[
            Text(t('memory_proposals'), style: Theme.of(ctx).textTheme.titleMedium),
            const SizedBox(height: 6),
            for (final p in _memoryProposals)
              Card(
                color: Theme.of(ctx).colorScheme.secondaryContainer,
                child: Padding(
                  padding: const EdgeInsets.all(12),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text((p['topic'] ?? '').toString(), style: const TextStyle(fontWeight: FontWeight.bold)),
                      const SizedBox(height: 4),
                      Text((p['text'] ?? '').toString()),
                      const SizedBox(height: 8),
                      Row(
                        children: [
                          FilledButton(
                            onPressed: () async {
                              await _client.learningAction({
                                'action': 'memory_approve',
                                'project': _learningProject,
                                'id': p['id'],
                                'text': p['text'],
                                'review': p['review_hash'],
                              });
                              _refreshLearning();
                            },
                            child: Text(t('approve')),
                          ),
                          const SizedBox(width: 8),
                          OutlinedButton(
                            onPressed: () async {
                              await _client.learningAction({
                                'action': 'memory_reject',
                                'project': _learningProject,
                                'id': p['id'],
                                'review': p['review_hash'],
                              });
                              _refreshLearning();
                            },
                            child: Text(t('deny')),
                          ),
                        ],
                      ),
                    ],
                  ),
                ),
              ),
            const SizedBox(height: 14),
          ],
          Row(
            children: [
              Expanded(
                child: Text('${t('memory_active')} (${_memoryEntries.length})', style: Theme.of(ctx).textTheme.titleMedium),
              ),
              if (_memoryEntries.length > 1)
                TextButton.icon(
                  onPressed: () async {
                    final r = await _client.learningAction({'action': 'consolidate', 'project': _learningProject});
                    if (!mounted) return;
                    _toast('✅ Καθαρίστηκαν ${r['merged'] ?? 0} διπλότυπα');
                    _refreshLearning();
                  },
                  icon: const Icon(Icons.cleaning_services_outlined, size: 16),
                  label: const Text('Καθαρισμός'),
                ),
            ],
          ),
          const SizedBox(height: 6),
          for (final m in _memoryEntries)
            Card(
              child: ListTile(
                title: Text((m['topic'] ?? '').toString(), style: const TextStyle(fontWeight: FontWeight.w600)),
                subtitle: Text((m['text'] ?? '').toString()),
                trailing: IconButton(
                  icon: const Icon(Icons.delete_outline),
                  onPressed: () async {
                    await _client.learningAction({
                      'action': 'memory_forget',
                      'project': _learningProject,
                      'id': m['id'],
                    });
                    _refreshLearning();
                  },
                ),
              ),
            ),
          const SizedBox(height: 16),
          Row(
            children: [
              Expanded(
                child: Text('🧑‍💻 Δικά σου & AI Skills (${customSkills.length})', style: Theme.of(ctx).textTheme.titleMedium),
              ),
              FilledButton.tonalIcon(
                onPressed: () => _openImportSkillDialog(ctx),
                icon: const Icon(Icons.file_download_outlined, size: 18),
                label: const Text('SKILL.md'),
              ),
            ],
          ),
          const SizedBox(height: 6),
          if (customSkills.isEmpty)
            const Padding(
              padding: EdgeInsets.symmetric(vertical: 8),
              child: Text('Πάτα «SKILL.md» για εισαγωγή ή /learn στο chat για να φτιάξει ο agent δικά σου skills.', style: TextStyle(fontSize: 12)),
            ),
          for (final sk in customSkills)
            Card(
              child: ListTile(
                leading: const Icon(Icons.auto_fix_high),
                title: Text('/${sk['name'] ?? ''}'),
                subtitle: Text((sk['description'] ?? '').toString(), maxLines: 2, overflow: TextOverflow.ellipsis),
                trailing: Row(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    IconButton(
                      icon: const Icon(Icons.delete_outline, size: 20),
                      onPressed: () async {
                        await _client.learningAction({
                          'action': 'skill_delete',
                          'project': _learningProject,
                          'name': sk['name'],
                        });
                        _refreshLearning();
                      },
                    ),
                    FilledButton.tonal(
                      onPressed: () => _sendPrompt('/${sk['name']} '),
                      child: const Icon(Icons.play_arrow),
                    ),
                  ],
                ),
              ),
            ),
          const SizedBox(height: 14),
          Text('📦 Ενσωματωμένα Skills (${builtinSkills.length})', style: Theme.of(ctx).textTheme.titleMedium),
          const SizedBox(height: 6),
          for (final sk in builtinSkills)
            Card(
              child: ListTile(
                leading: const Icon(Icons.inventory_2_outlined),
                title: Text('/${sk['name'] ?? ''}'),
                subtitle: Text((sk['description'] ?? '').toString(), maxLines: 2, overflow: TextOverflow.ellipsis),
                trailing: FilledButton.tonal(
                  onPressed: () => _sendPrompt('/${sk['name']} '),
                  child: const Icon(Icons.play_arrow),
                ),
              ),
            ),
        ],
      ),
    );
  }

}
