import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:mobile_scanner/mobile_scanner.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'l10n/strings.dart';
import 'services/engine_client.dart';
import 'services/transfer_manager.dart';
import 'widgets/markdown_message.dart';

part 'screens/actions_ext.dart';
part 'screens/home_tab.dart';
part 'screens/transfers_tab.dart';
part 'screens/chat_tab.dart';
part 'screens/brain_agenda_tab.dart';
part 'screens/files_tab.dart';
part 'screens/settings_tab.dart';

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  runApp(const AkatikitoMobileApp());
}

bool _hasErr(Map<String, dynamic> m) =>
    m['error'] != null && m['error'].toString().trim().isNotEmpty;

const List<String> _providers = [
  'DeepSeek',
  'Google Gemini',
  'Anthropic (Claude)',
  'OpenAI',
  'OpenRouter',
  'NanoGPT (συνδρομή)',
  'NanoGPT (credits)',
  'Z.ai (GLM)',
  'Ollama (τοπικό)',
  'Custom',
];

const Map<String, List<String>> _suggestedModels = {
  'DeepSeek': ['deepseek-chat', 'deepseek-reasoner'],
  'Google Gemini': ['gemini-2.5-pro', 'gemini-2.5-flash', 'gemini-2.0-flash'],
  'Anthropic (Claude)': ['claude-sonnet-4-20250514', 'claude-3-7-sonnet-20250219', 'claude-3-5-haiku-20241022'],
  'OpenAI': ['gpt-4o-mini', 'gpt-4o', 'gpt-4.1-mini'],
  'OpenRouter': ['deepseek/deepseek-chat', 'anthropic/claude-sonnet-4', 'google/gemini-2.5-flash'],
  'NanoGPT (συνδρομή)': ['deepseek-ai/DeepSeek-V3.1', 'qwen/qwen3.5-32b'],
  'NanoGPT (credits)': ['deepseek-ai/DeepSeek-V3.1'],
  'Z.ai (GLM)': ['glm-4.6', 'glm-4.5', 'glm-4.5-air'],
  'Ollama (τοπικό)': ['qwen2.5-coder:7b', 'llama3.2'],
  'Custom': [],
};

const List<String> _modes = ['auto', 'assistant', 'ask', 'code', 'debug'];

class AkatikitoMobileApp extends StatefulWidget {
  final EngineClient? client;
  const AkatikitoMobileApp({super.key, this.client});

  @override
  State<AkatikitoMobileApp> createState() => _AkatikitoMobileAppState();
}

class _AkatikitoMobileAppState extends State<AkatikitoMobileApp>
    with WidgetsBindingObserver {
  final GlobalKey<ScaffoldState> _scaffoldKey = GlobalKey<ScaffoldState>();
  final GlobalKey<ScaffoldMessengerState> _messengerKey =
      GlobalKey<ScaffoldMessengerState>();
  final ValueNotifier<int> _dataRevision = ValueNotifier<int>(0);
  late final EngineClient _client = widget.client ?? EngineClient();
  late final TransferManager _transferManager = TransferManager(_client);
  bool _appInForeground = true;
  String _lang = 'el';
  ThemeMode _themeMode = ThemeMode.dark;
  int _tabIndex = 0;

  bool _engineReady = false;
  bool _connected = false;
  bool _pcOnline = false;
  bool _pcAuthExpired = false;
  int _pcPollFails = 0;
  bool _pollInFlight = false;
  int _offlineTicks = 0;
  bool _busy = false;
  String _engineBanner = '';
  String _streamingText = '';
  String _livePhase = '';
  DateTime? _busyStartedAt;
  String _lastDoneSummary = '';
  bool _stepsExpanded = false;
  final List<String> _liveSteps = [];
  String _mode = 'auto';
  int _lastSeq = 0;
  Timer? _pollTimer;

  // Real data lists
  final List<Map<String, String>> _messages = [];
  final List<Map<String, dynamic>> _pendingAttachments = [];
  List<dynamic> _queuedMessages = [];
  List<dynamic> _sessions = [];
  List<dynamic> _routines = [];
  List<dynamic> _approvals = [];
  List<dynamic> _agendaTasks = [];
  List<dynamic> _memoryProposals = [];
  List<dynamic> _memoryEntries = [];
  List<dynamic> _skillsCatalog = [];
  List<dynamic> _docResults = [];
  List<dynamic> _treeEntries = [];
  String _currentTreePath = '.';
  String _treeError = '';
  String _pcCurrentProject = '';
  List<String> _pcRecentProjects = [];
  bool _transferBusy = false;
  double? _transferProgress;
  String _transferLabel = '';
  String _lastDownloadUri = '';
  String _lastDownloadName = '';
  String _learningProject = '';

  final TextEditingController _promptCtrl = TextEditingController();
  final TextEditingController _docSearchCtrl = TextEditingController();
  final ScrollController _chatScrollCtrl = ScrollController();
  bool _showScrollDown = false;

  void _scrollChatToBottom({bool force = false}) {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!_chatScrollCtrl.hasClients) return;
      final pos = _chatScrollCtrl.position;
      final nearBottom = (pos.maxScrollExtent - pos.pixels) < 160;
      if (force || nearBottom) {
        _chatScrollCtrl.animateTo(
          pos.maxScrollExtent,
          duration: const Duration(milliseconds: 220),
          curve: Curves.easeOut,
        );
      }
    });
  }

  // Provider settings
  String _provider = 'DeepSeek';
  List<String> _availableModels = ['deepseek-chat', 'deepseek-reasoner'];
  bool _loadingModels = false;
  final TextEditingController _modelCtrl = TextEditingController(text: 'deepseek-chat');
  final TextEditingController _fastModelCtrl = TextEditingController();
  final TextEditingController _smartModelCtrl = TextEditingController();
  String _fastProvider = '';
  String _smartProvider = '';
  bool _useAutoRouting = true;
  String _activeModel = '';
  int? _speakingIdx;
  final TextEditingController _baseUrlCtrl = TextEditingController();
  final TextEditingController _apiKeyCtrl = TextEditingController();

  // Saved PC pairing
  bool _hasSavedPc = false;
  final TextEditingController _pairUriCtrl = TextEditingController();

  String t(String key) => MobileStrings.of(_lang, key);

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _initPrefsAndEngine();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    final inFg = state == AppLifecycleState.resumed;
    if (inFg == _appInForeground) return;
    _appInForeground = inFg;
    if (inFg && _engineReady) {
      if (_client.usePcCore && !_pcOnline && !_pcAuthExpired) {
        _client.probeBestPcUrl().then((ok) {
          if (ok && mounted) {
            setState(() {
              _pcOnline = true;
              _pcPollFails = 0;
              _connected = true;
              _engineBanner = '';
            });
            _refreshAllRealData();
          }
        });
      } else if (!_client.usePcCore && !_connected) {
        _autoReconnectIfSaved();
      }
    }
  }

  String _localApiKeyStorageKey(String provider) =>
      'local_api_key_${provider.toLowerCase().replaceAll(RegExp(r'[^a-z0-9]+'), '_')}';

  Future<String> _readSavedLocalApiKey(String provider) async {
    try {
      return (await const FlutterSecureStorage().read(key: _localApiKeyStorageKey(provider))) ?? '';
    } catch (_) {
      return '';
    }
  }

  Future<void> _saveLocalApiKey(String provider, String apiKey) async {
    if (apiKey.trim().isEmpty) return;
    try {
      await const FlutterSecureStorage().write(
        key: _localApiKeyStorageKey(provider),
        value: apiKey.trim(),
      );
    } catch (_) {}
  }

  Future<void> _initPrefsAndEngine() async {
    final prefs = await SharedPreferences.getInstance();
    if (!mounted) return;
    final savedPcUrl = prefs.getString('pc_url') ?? '';
    final savedPcLanUrl = prefs.getString('pc_lan_url') ?? '';
    const secureStorage = FlutterSecureStorage();
    String savedPcTok = '';
    try {
      savedPcTok = (await secureStorage.read(key: 'pc_session_token')) ?? '';
    } catch (_) {}
    if (savedPcTok.isEmpty) {
      // One-time migration from legacy SharedPreferences to encrypted secure storage
      final legacyTok = prefs.getString('pc_session_token') ?? '';
      if (legacyTok.isNotEmpty) {
        savedPcTok = legacyTok;
        try {
          await secureStorage.write(key: 'pc_session_token', value: legacyTok);
          await prefs.remove('pc_session_token');
        } catch (_) {}
      }
    }
    if (savedPcUrl.isNotEmpty && savedPcTok.isNotEmpty) {
      _client.pcUrl = savedPcUrl;
      _client.pcLanUrl = savedPcLanUrl;
      _client.pcSessionToken = savedPcTok;
      _hasSavedPc = true;
    }
    final savedProvider = prefs.getString('provider') ?? 'DeepSeek';
    final savedLocalKey = await _readSavedLocalApiKey(savedProvider);
    if (!mounted) return;
    setState(() {
      _lang = prefs.getString('ui_lang') ?? 'el';
      _themeMode = (prefs.getString('ui_theme') ?? 'dark') == 'light'
          ? ThemeMode.light
          : ThemeMode.dark;
      _provider = savedProvider;
      final defaults = _suggestedModels[_provider] ?? ['deepseek-chat'];
      _availableModels = List<String>.from(defaults);
      final savedModel = prefs.getString('model') ?? (defaults.isNotEmpty ? defaults.first : '');
      _fastProvider = prefs.getString('fast_provider') ?? '';
      _fastModelCtrl.text = prefs.getString('fast_model') ?? '';
      _smartProvider = prefs.getString('smart_provider') ?? '';
      _smartModelCtrl.text = prefs.getString('smart_model') ?? '';
      _baseUrlCtrl.text = prefs.getString('base_url') ?? '';
      if (savedLocalKey.isNotEmpty) {
        _apiKeyCtrl.text = savedLocalKey;
      }
      _useAutoRouting = prefs.getBool('use_auto_routing') ?? true;
      _activeModel = savedModel;
      if (savedModel.isNotEmpty && !_availableModels.contains(savedModel)) {
        _availableModels.insert(0, savedModel);
      }
      _modelCtrl.text = savedModel;
    });

    final boot = await _client.startLocalEngine();
    if (!mounted) return;
    setState(() {
      _engineReady = boot['ok'] == true;
      _engineBanner = boot['ok'] == true ? '' : (boot['error'] ?? '').toString();
    });
    if (_engineReady) {
      await _autoReconnectIfSaved();
      _startPolling();
      _refreshAllRealData();
    }
  }

  Future<void> _autoReconnectIfSaved() async {
    try {
      final st = await _client.status();
      if (st['connected'] == true) {
        if (mounted) {
          setState(() {
            _connected = true;
            if (!_client.usePcCore) _engineBanner = '';
          });
        }
        return;
      }
      if (!_client.usePcCore && _modelCtrl.text.trim().isNotEmpty) {
        String keyToUse = _apiKeyCtrl.text.trim();
        if (keyToUse.isEmpty) {
          keyToUse = await _readSavedLocalApiKey(_provider);
          if (keyToUse.isNotEmpty && mounted) {
            _apiKeyCtrl.text = keyToUse;
          }
        }
        final res = await _client.connectLocalProvider(
          provider: _provider,
          model: _modelCtrl.text.trim(),
          apiKey: keyToUse,
          baseUrl: _provider == 'Custom' ? _baseUrlCtrl.text.trim() : '',
        );
        if (mounted && !_hasErr(res) && res['connected'] == true) {
          setState(() {
            _connected = true;
            _activeModel = _modelCtrl.text.trim();
            _engineBanner = '';
          });
          return;
        }
      }
      if (mounted && !_client.usePcCore) {
        setState(() {
          _connected = false;
          _engineBanner = '🔑 Αυτόνομη λειτουργία (Local): Βάλε API Key στις Ρυθμίσεις για να δουλεύει χωρίς PC.';
        });
      }
    } catch (_) {}
  }

  Future<void> _refreshAllRealData() async {
    if (!_client.isReady) return;
    await Future.wait([
      _refreshSessionsAndRoutines(),
      _refreshAgenda(),
      _refreshLearning(),
      _refreshTree(_currentTreePath),
    ]);
  }

  Future<void> _refreshSessionsAndRoutines() async {
    try {
      final sRes = await _client.listSessions();
      final rRes = await _client.listRoutines();
      if (!mounted) return;
      setState(() {
        _sessions = (sRes['sessions'] as List?) ?? [];
        _routines = (rRes['routines'] as List?) ?? [];
      });
    } catch (_) {}
  }

  Future<void> _refreshAgenda() async {
    try {
      final res = await _client.agendaList();
      if (!mounted) return;
      setState(() => _agendaTasks = (res['tasks'] as List?) ?? []);
    } catch (_) {}
  }

  Future<void> _refreshLearning() async {
    try {
      final res = await _client.learningView(0);
      if (!mounted || _hasErr(res)) return;
      final profile = res['profile'] is Map ? res['profile'] as Map : {};
      final skills = res['skills'] is Map ? res['skills'] as Map : {};
      setState(() {
        _learningProject = (res['project'] ?? '').toString();
        _memoryProposals = (profile['proposals'] as List?) ?? [];
        _memoryEntries = (profile['entries'] as List?) ?? [];
        _skillsCatalog = (skills['catalog'] as List?) ?? [];
      });
      _dataRevision.value++;
    } catch (_) {}
  }

  void _toast(String msg) {
    if (!mounted) return;
    final messenger = _messengerKey.currentState;
    if (messenger == null) return;
    messenger
      ..hideCurrentSnackBar()
      ..showSnackBar(SnackBar(content: Text(msg)));
  }

  Future<void> _refreshPcProjects() async {
    if (!_client.hasPcConnection) return;
    try {
      final res = await _client.listPcProjects();
      if (!mounted || _hasErr(res)) return;
      final cur = (res['current'] ?? '').toString();
      final rec = ((res['recent'] as List?) ?? []).map((e) => e.toString()).where((e) => e.isNotEmpty).toList();
      if (cur.isNotEmpty && !rec.contains(cur)) rec.insert(0, cur);
      final changed = _pcCurrentProject.isNotEmpty && cur.isNotEmpty && cur != _pcCurrentProject;
      setState(() {
        _pcCurrentProject = cur;
        _pcRecentProjects = rec;
        if (changed) _currentTreePath = '.';
      });
      if (changed) await _refreshTree('.');
    } catch (_) {}
  }

  Future<void> _switchPcProject(String project) async {
    if (project.isEmpty) return;
    setState(() => _transferBusy = true);
    final res = await _client.switchPcProject(project);
    if (!mounted) return;
    setState(() => _transferBusy = false);
    if (_hasErr(res)) {
      _toast(res['error'].toString());
      return;
    }
    setState(() => _pcCurrentProject = project);
    await _refreshTree('.');
    _toast('PC Project: ${project.replaceAll('\\', '/').split('/').last}');
  }

  Future<void> _refreshTree([String path = '.']) async {
    try {
      final res = await _client.listTree(path);
      if (!mounted) return;
      if (_hasErr(res)) {
        setState(() {
          _treeError = (res['error'] ?? '').toString();
          _treeEntries = [];
        });
        return;
      }
      setState(() {
        _treeError = '';
        _currentTreePath = (res['path'] ?? path).toString();
        _treeEntries = (res['entries'] as List?) ?? [];
      });
      _dataRevision.value++;
      if (_client.usePcCore && _pcRecentProjects.isEmpty) {
        _refreshPcProjects();
      }
    } catch (e) {
      if (mounted) setState(() => _treeError = e.toString());
    }
  }

  Future<void> _createLocalProjectFolder(BuildContext ctx) async {
    if (_client.localWorkspace.isEmpty) return;
    final ctrl = TextEditingController();
    final name = await showDialog<String>(
      context: ctx,
      builder: (dCtx) => AlertDialog(
        title: const Text('📁 Νέος Φάκελος Έργου'),
        content: TextField(
          controller: ctrl,
          autofocus: true,
          decoration: const InputDecoration(hintText: 'π.χ. ergasia_2026', border: OutlineInputBorder()),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(dCtx), child: const Text('Άκυρο')),
          FilledButton(onPressed: () => Navigator.pop(dCtx, ctrl.text.trim()), child: const Text('Δημιουργία')),
        ],
      ),
    );
    if (name == null || name.isEmpty) return;
    final clean = name.replaceAll(RegExp(r'[^a-zA-Z0-9._\-\u0370-\u03FF ]+'), '_').trim();
    if (clean.isEmpty) return;
    final base = _currentTreePath == '.' ? _client.localWorkspace : '${_client.localWorkspace}/$_currentTreePath';
    await Directory('$base/$clean').create(recursive: true);
    await _refreshTree(_currentTreePath);
    _toast('Δημιουργήθηκε: $clean');
  }

  Future<void> _copyLocalEntryToPc(Map entry) async {
    if (!_client.hasPcConnection) {
      _toast('Σύνδεσε πρώτα το PC με QR από τα Settings.');
      return;
    }
    final rel = (entry['path'] ?? '').toString().replaceAll('\\', '/');
    final isDir = entry['type'] == 'dir';
    if (rel.isEmpty || _client.localWorkspace.isEmpty) return;
    setState(() => _transferBusy = true);
    try {
      final fullPath = '${_client.localWorkspace}/$rel';
      final remoteRel = 'from_mobile/$rel';
      final res = isDir
          ? await _client.copyLocalFolderToPc(Directory(fullPath), remoteRel)
          : await _client.uploadFileToPc(File(fullPath), remoteRel);
      if (!mounted) return;
      if (res['ok'] == true) {
        final msg = isDir
            ? '✅ Αντιγράφηκαν ${res['uploaded']} αρχεία στο PC ($remoteRel)'
            : '✅ Στάλθηκε στο PC: ${res['path']}';
        _toast(msg);
      } else {
        _toast('⚠️ ${res['error'] ?? 'Αποτυχία αποστολής'}');
      }
    } finally {
      if (mounted) setState(() => _transferBusy = false);
    }
  }

  Future<void> _pickAndUploadToPc() async {
    if (!_client.hasPcConnection) {
      _toast('Σύνδεσε πρώτα το PC με QR από τα Settings.');
      return;
    }
    final picked = await FilePicker.platform.pickFiles(withData: false);
    if (picked == null || picked.files.isEmpty) return;
    final p = picked.files.first.path;
    final name = picked.files.first.name;
    if (p == null || p.isEmpty) return;
    setState(() => _transferBusy = true);
    try {
      final dirPrefix = (_currentTreePath == '.' || _currentTreePath.isEmpty) ? 'from_mobile' : _currentTreePath;
      final remoteRel = '$dirPrefix/$name';
      final res = await _client.uploadFileToPc(File(p), remoteRel);
      if (!mounted) return;
      if (res['ok'] == true) {
        _toast('✅ Ανέβηκε στο PC: ${res['path']}');
        if (_client.usePcCore) await _refreshTree(_currentTreePath);
      } else {
        _toast('⚠️ ${res['error'] ?? 'Αποτυχία αποστολής'}');
      }
    } finally {
      if (mounted) setState(() => _transferBusy = false);
    }
  }

  Future<void> _downloadPcFileToPhone(String remoteRelPath, {bool isFolderZip = false}) async {
    if (!_client.hasPcConnection) return;
    setState(() {
      _transferBusy = true;
      _transferProgress = null;
      _transferLabel = isFolderZip ? '📦 Συμπίεση φακέλου στο PC…' : '⬇️ Λήψη αρχείου…';
    });
    int lastUiTick = 0;
    try {
      final stagingDir = Directory('${_client.localWorkspace}/from_pc');
      await stagingDir.create(recursive: true);
      final res = await _client.downloadFileFromPc(
        remoteRelPath,
        stagingDir,
        isFolderZip: isFolderZip,
        onProgress: (rec, tot) {
          final now = DateTime.now().millisecondsSinceEpoch;
          if (now - lastUiTick < 120 && (tot <= 0 || rec < tot)) return;
          lastUiTick = now;
          if (!mounted) return;
          setState(() {
            _transferProgress = tot > 0 ? (rec / tot).clamp(0.0, 1.0) : null;
            final mbRec = (rec / (1024 * 1024)).toStringAsFixed(1);
            if (tot > 0) {
              final pct = ((rec / tot) * 100).round();
              final mbTot = (tot / (1024 * 1024)).toStringAsFixed(1);
              _transferLabel = '⬇️ $pct% ($mbRec / $mbTot MB)';
            } else {
              _transferLabel = '⬇️ $mbRec MB…';
            }
          });
        },
      );
      if (!mounted) return;
      if (res['ok'] == true) {
        final localPath = (res['path'] ?? '').toString();
        final fileName = (res['fileName'] ?? remoteRelPath.replaceAll('\\', '/').split('/').last).toString();
        final kb = (((res['size'] as num?)?.toInt() ?? 0) / 1024).toStringAsFixed(1);
        String savedLabel = localPath;
        String dlUri = '';
        try {
          const ch = MethodChannel('akatikito/engine');
          final dl = await ch.invokeMethod<dynamic>('saveToDownloads', {
            'sourcePath': localPath,
            'fileName': fileName,
          });
          if (dl is Map && dl['ok'] == true) {
            savedLabel = (dl['displayPath'] ?? 'Download/Akatikito/$fileName').toString();
            dlUri = (dl['uri'] ?? '').toString();
          }
        } catch (_) {
          // Keep staged local copy if native MediaStore is unavailable
        }
        if (!mounted) return;
        setState(() {
          _lastDownloadUri = dlUri;
          _lastDownloadName = fileName;
        });
        _toast('✅ Αποθηκεύτηκε στα Downloads ($kb KB): $savedLabel');
      } else {
        _toast('⚠️ ${res['error'] ?? 'Αποτυχία λήψης'}');
      }
    } finally {
      if (mounted) {
        setState(() {
          _transferBusy = false;
          _transferProgress = null;
          _transferLabel = '';
        });
      }
    }
  }

  Future<void> _openLastDownload({bool share = false}) async {
    if (_lastDownloadUri.isEmpty) return;
    try {
      const ch = MethodChannel('akatikito/engine');
      final res = await ch.invokeMethod<dynamic>('openUri', {
        'uri': _lastDownloadUri,
        'share': share,
      });
      if (res is Map && res['ok'] != true && res['error'] != null) {
        _toast('⚠️ ${res['error']}');
      }
    } catch (e) {
      _toast('⚠️ $e');
    }
  }

  void _startPolling() {
    _pollTimer?.cancel();
    _pollTimer = Timer.periodic(const Duration(milliseconds: 500), (_) async {
      if (!_appInForeground || !_client.isReady || _pollInFlight) return;
      if (_client.usePcCore && !_pcOnline) {
        if (_pcAuthExpired) return; // Never ping-loop when session expired — wait for user QR re-pair
        _offlineTicks++;
        if (_offlineTicks % 8 != 0) return; // Gentle reconnect check every ~4s when PC is offline
        _pollInFlight = true;
        try {
          final back = await _client.probeBestPcUrl();
          if (back && mounted) {
            setState(() {
              _pcOnline = true;
              _pcPollFails = 0;
              _connected = true;
              _engineBanner = '';
            });
            _refreshAllRealData();
          }
        } finally {
          _pollInFlight = false;
        }
        return;
      }
      _pollInFlight = true;
      try {
        final st = await _client.poll(_lastSeq);
        if (!mounted) return;
        final errStr = (st['error'] ?? '').toString().trim();
        final isAuthErr = st['auth_expired'] == true;
        if (_client.usePcCore && isAuthErr) {
          setState(() {
            _pcAuthExpired = true;
            _pcOnline = false;
            _connected = false;
            _busy = false;
            _engineBanner = '🔑 Η σύζευξη με το PC έληξε. Πάτα Settings → Scan QR για επανασύνδεση.';
          });
          return;
        }
        final isConnErr = errStr.isNotEmpty &&
            (errStr.contains('SocketException') ||
                errStr.contains('ClientException') ||
                errStr.contains('Connection refused') ||
                errStr.contains('Connection reset') ||
                errStr.contains('Failed host lookup') ||
                errStr.contains('TimeoutException'));
        if (_client.usePcCore && isConnErr) {
          _pcPollFails++;
          if (_pcPollFails >= 2 && (_pcOnline || _connected || _engineBanner.isEmpty)) {
            setState(() {
              _pcOnline = false;
              _connected = false;
              _busy = false;
              _engineBanner = '🔴 PC Offline — η σύνδεση με τον υπολογιστή έκλεισε. Άνοιξε ξανά το PC ή γύρνα σε 📱 Local.';
            });
          }
          return;
        }
        if (_client.usePcCore) {
          _pcPollFails = 0;
          if (!_pcOnline) {
            setState(() {
              _pcOnline = true;
              _engineBanner = '';
            });
          }
        }
        final nextSeq = (st['last_seq'] as num?)?.toInt() ?? _lastSeq;
        final isBusy = st['busy'] == true;
        final wasBusy = _busy;
        final transcript = (st['transcript'] as List?) ?? [];
        final streamMap = st['stream'] is Map ? st['stream'] as Map : null;
        final liveTxt = (streamMap != null && streamMap['status'] == 'active')
            ? (streamMap['text'] ?? '').toString()
            : '';
        final approvals = (st['approvals'] as List?) ?? [];
        final queued = st['queued_messages'] is List ? (st['queued_messages'] as List) : null;
        final events = (st['events'] as List?) ?? [];
        final startedAtSec = (st['started_at'] as num?)?.toDouble() ?? 0.0;
        final liveReasoning = (streamMap != null && streamMap['status'] == 'active')
            ? (streamMap['reasoning'] ?? '').toString().trim()
            : '';
        String fatalErr = '';
        final List<String> newSteps = [];
        String latestPhase = '';
        for (final ev in events) {
          if (ev is! Map) continue;
          final kind = (ev['kind'] ?? '').toString();
          final d = ev['data'] is Map ? ev['data'] as Map : const {};
          if (kind == 'fatal') {
            fatalErr = (d['text'] ?? '').toString().trim();
          } else if (kind == 'tool' || kind == 'tool_call') {
            final name = (d['name'] ?? d['tool'] ?? 'tool').toString();
            final arg = (d['path'] ?? d['command'] ?? d['summary'] ?? d['args'] ?? '').toString().trim();
            final shortArg = arg.length > 60 ? '${arg.substring(0, 60)}…' : arg;
            final line = shortArg.isNotEmpty ? '🔧 $name: $shortArg' : '🔧 $name';
            newSteps.add(line);
            latestPhase = line;
          } else if (kind == 'result' || kind == 'tool_result') {
            final name = (d['name'] ?? d['tool'] ?? '').toString();
            final ok = d['ok'] != false && (d['error'] == null || d['error'].toString().isEmpty);
            if (name.isNotEmpty) {
              newSteps.add(ok ? '✓ $name' : '⚠️ $name');
            }
          } else if (kind == 'subtask') {
            final title = (d['title'] ?? d['name'] ?? d['status'] ?? 'subtask').toString();
            final line = '🧩 $title';
            newSteps.add(line);
            latestPhase = line;
          } else if (kind == 'steer') {
            final txt = (d['text'] ?? '').toString().trim();
            if (txt.isNotEmpty) newSteps.add('🧭 $txt');
          } else if (kind == 'status' || kind == 'thinking' || kind == 'plan') {
            final txt = (d['text'] ?? d['message'] ?? '').toString().trim();
            if (txt.isNotEmpty) {
              latestPhase = '🧠 ${txt.length > 70 ? '${txt.substring(0, 70)}…' : txt}';
            }
          }
        }
        final hadApprovals = _approvals.isNotEmpty;
        final prevMsgCount = _messages.length;
        final prevStreamLen = _streamingText.length;
        setState(() {
          _lastSeq = nextSeq;
          _busy = isBusy;
          if (!wasBusy && isBusy) {
            _liveSteps.clear();
            _lastDoneSummary = '';
            _busyStartedAt = startedAtSec > 0
                ? DateTime.fromMillisecondsSinceEpoch((startedAtSec * 1000).round())
                : DateTime.now();
            _livePhase = '🧠 Επεξεργασία…';
          } else if (isBusy && _busyStartedAt == null) {
            _busyStartedAt = startedAtSec > 0
                ? DateTime.fromMillisecondsSinceEpoch((startedAtSec * 1000).round())
                : DateTime.now();
          }
          if (newSteps.isNotEmpty) {
            _liveSteps.addAll(newSteps);
            if (_liveSteps.length > 20) {
              _liveSteps.removeRange(0, _liveSteps.length - 20);
            }
          }
          if (isBusy) {
            if (latestPhase.isNotEmpty) {
              _livePhase = latestPhase;
            } else if (liveTxt.isNotEmpty) {
              _livePhase = '✍️ Γράφει απάντηση…';
            } else if (liveReasoning.isNotEmpty) {
              _livePhase = '🧠 Σκέφτεται…';
            } else if (_livePhase.isEmpty) {
              _livePhase = _client.usePcCore ? '⚡ Δουλεύει στο PC…' : '⚡ Δουλεύει τοπικά…';
            }
          } else if (wasBusy && !isBusy) {
            final secs = _busyStartedAt != null
                ? DateTime.now().difference(_busyStartedAt!).inSeconds
                : 0;
            _lastDoneSummary = secs > 0 ? '✅ Ολοκληρώθηκε (${secs}s)' : '✅ Ολοκληρώθηκε';
            _livePhase = '';
            _busyStartedAt = null;
          }
          _connected = st['connected'] == true;
          if (!_client.usePcCore && _connected && _engineBanner.startsWith('🔑')) {
            _engineBanner = '';
          }
          _streamingText = liveTxt;
          _approvals = approvals;
          if (queued != null) _queuedMessages = queued;
          if (st['auto_mode'] == true) {
            _mode = 'auto';
          } else if (st['mode'] is String && _modes.contains(st['mode'])) {
            _mode = st['mode'] as String;
          }
          if (st['model'] is String && (st['model'] as String).isNotEmpty) {
            _activeModel = st['model'] as String;
          }
          if (transcript.isNotEmpty) {
            _messages
              ..clear()
              ..addAll(transcript.map((m) => {
                    'role': (m['role'] ?? 'assistant').toString(),
                    'text': (m['text'] ?? '').toString(),
                    'model': (m['model'] ?? '').toString(),
                  }));
          }
          final shownErr = fatalErr.isNotEmpty ? fatalErr : (!isBusy ? errStr : '');
          if (shownErr.isNotEmpty &&
              (_messages.isEmpty || _messages.last['text'] != '⚠️ $shownErr')) {
            _messages.add({'role': 'assistant', 'text': '⚠️ $shownErr'});
          }
        });
        if (!hadApprovals && approvals.isNotEmpty) {
          HapticFeedback.heavyImpact();
        }
        if (_messages.length > prevMsgCount || liveTxt.length > prevStreamLen || newSteps.isNotEmpty) {
          _scrollChatToBottom();
        }
        if (wasBusy && !isBusy) {
          HapticFeedback.mediumImpact();
          if (mounted) _toast(_lastDoneSummary.isNotEmpty ? _lastDoneSummary : '✅ Ολοκληρώθηκε!');
          _refreshAllRealData();
        }
      } catch (_) {
        if (_client.usePcCore && mounted) {
          _pcPollFails++;
          if (_pcPollFails >= 2 && _pcOnline) {
            setState(() {
              _pcOnline = false;
              _connected = false;
              _busy = false;
              _engineBanner = '🔴 PC Offline — αυτόματη αναζήτηση κάθε 4s…';
            });
          }
        }
      } finally {
        _pollInFlight = false;
      }
    });
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _pollTimer?.cancel();
    _transferManager.dispose();
    _dataRevision.dispose();
    _chatScrollCtrl.dispose();
    _promptCtrl.dispose();
    _docSearchCtrl.dispose();
    _modelCtrl.dispose();
    _fastModelCtrl.dispose();
    _smartModelCtrl.dispose();
    _baseUrlCtrl.dispose();
    _apiKeyCtrl.dispose();
    _pairUriCtrl.dispose();
    super.dispose();
  }

  Future<void> _setLang(String code) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString('ui_lang', code);
    setState(() => _lang = code);
  }

  Future<void> _toggleTheme() async {
    final next = _themeMode == ThemeMode.dark ? ThemeMode.light : ThemeMode.dark;
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString('ui_theme', next == ThemeMode.light ? 'light' : 'dark');
    setState(() => _themeMode = next);
  }


  void _updateState(VoidCallback fn) {
    if (mounted) setState(fn);
  }


  Widget _buildTopDeviceSwitcher(BuildContext ctx) {
    final cs = Theme.of(ctx).colorScheme;
    final isPc = _client.usePcCore;
    return Container(
      margin: const EdgeInsets.symmetric(vertical: 8),
      padding: const EdgeInsets.all(2),
      decoration: BoxDecoration(
        color: cs.surfaceContainerHighest,
        borderRadius: BorderRadius.circular(999),
        border: Border.all(color: cs.outlineVariant, width: 1),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          _devicePillSeg(
            ctx,
            active: !isPc,
            icon: Icons.smartphone_rounded,
            label: 'Κινητό',
            onTap: () {
              if (isPc) _togglePcCoreSwitch(ctx, false);
            },
          ),
          _devicePillSeg(
            ctx,
            active: isPc,
            icon: Icons.computer_rounded,
            label: 'PC',
            onTap: () {
              if (!isPc) _togglePcCoreSwitch(ctx, true);
            },
          ),
        ],
      ),
    );
  }

  Widget _devicePillSeg(
    BuildContext ctx, {
    required bool active,
    required IconData icon,
    required String label,
    required VoidCallback onTap,
  }) {
    final cs = Theme.of(ctx).colorScheme;
    return InkWell(
      borderRadius: BorderRadius.circular(999),
      onTap: onTap,
      child: Container(
        padding: const EdgeInsets.symmetric(horizontal: 9, vertical: 5),
        decoration: BoxDecoration(
          color: active ? cs.primary : Colors.transparent,
          borderRadius: BorderRadius.circular(999),
        ),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(
              icon,
              size: 14,
              color: active ? Colors.white : cs.onSurfaceVariant,
            ),
            const SizedBox(width: 4),
            Text(
              label,
              style: TextStyle(
                fontSize: 11.5,
                fontWeight: FontWeight.w600,
                color: active ? Colors.white : cs.onSurfaceVariant,
              ),
            ),
          ],
        ),
      ),
    );
  }

  String _currentScreenTitle() {
    switch (_tabIndex) {
      case 1:
        return t('tab_chat');
      case 2:
        return t('tab_files');
      case 3:
        return 'Εργασίες';
      case 4:
        return t('tab_settings');
      default:
        return t('app_title');
    }
  }

  @override
  Widget build(BuildContext context) {
    const akatiBlueLight = Color(0xFF2563EB);
    const akatiBlueDark = Color(0xFF4F8CFF);
    const hairlineLight = Color(0xFFDBE4F0);
    const hairlineDark = Color(0xFF263247);

    return MaterialApp(
      scaffoldMessengerKey: _messengerKey,
      title: 'Akatikito',
      debugShowCheckedModeBanner: false,
      themeMode: _themeMode,
      theme: ThemeData(
        colorScheme: ColorScheme.fromSeed(
          seedColor: akatiBlueLight,
          brightness: Brightness.light,
        ).copyWith(
          primary: akatiBlueLight,
          surface: const Color(0xFFF8FAFC),
          surfaceContainerHighest: const Color(0xFFFFFFFF),
          onSurface: const Color(0xFF0F172A),
          onSurfaceVariant: const Color(0xFF475569),
          outlineVariant: hairlineLight,
        ),
        scaffoldBackgroundColor: const Color(0xFFF8FAFC),
        cardTheme: CardTheme(
          elevation: 0,
          color: const Color(0xFFFFFFFF),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(14),
            side: const BorderSide(color: hairlineLight, width: 1),
          ),
        ),
        appBarTheme: const AppBarTheme(
          backgroundColor: Color(0xFFFFFFFF),
          foregroundColor: Color(0xFF0F172A),
          surfaceTintColor: Colors.transparent,
          elevation: 0,
        ),
        navigationBarTheme: NavigationBarThemeData(
          backgroundColor: const Color(0xFFFFFFFF),
          surfaceTintColor: Colors.transparent,
          indicatorColor: akatiBlueLight.withOpacity(0.14),
          height: 62,
          labelBehavior: NavigationDestinationLabelBehavior.alwaysShow,
        ),
        dividerTheme: const DividerThemeData(color: hairlineLight, thickness: 1, space: 1),
        useMaterial3: true,
      ),
      darkTheme: ThemeData(
        colorScheme: ColorScheme.fromSeed(
          seedColor: akatiBlueDark,
          brightness: Brightness.dark,
        ).copyWith(
          surface: const Color(0xFF0E1117),
          surfaceContainerHighest: const Color(0xFF161C27),
          primary: akatiBlueDark,
          primaryContainer: const Color(0xFF1D4ED8),
          onPrimaryContainer: Colors.white,
          onSurface: const Color(0xFFE6EDF3),
          onSurfaceVariant: const Color(0xFF8B9BB4),
          outlineVariant: hairlineDark,
        ),
        scaffoldBackgroundColor: const Color(0xFF0E1117),
        cardTheme: CardTheme(
          elevation: 0,
          color: const Color(0xFF161C27),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(14),
            side: const BorderSide(color: hairlineDark, width: 1),
          ),
        ),
        appBarTheme: const AppBarTheme(
          backgroundColor: Color(0xFF0E1117),
          foregroundColor: Color(0xFFE6EDF3),
          surfaceTintColor: Colors.transparent,
          elevation: 0,
        ),
        navigationBarTheme: NavigationBarThemeData(
          backgroundColor: const Color(0xFF131822),
          surfaceTintColor: Colors.transparent,
          indicatorColor: akatiBlueDark.withOpacity(0.18),
          height: 62,
          labelBehavior: NavigationDestinationLabelBehavior.alwaysShow,
        ),
        dividerTheme: const DividerThemeData(color: hairlineDark, thickness: 1, space: 1),
        cardColor: const Color(0xFF161C27),
        useMaterial3: true,
      ),
      home: Builder(
        builder: (ctx) {
          final cs = Theme.of(ctx).colorScheme;
          return Scaffold(
            key: _scaffoldKey,
            drawer: _buildSessionsDrawer(ctx),
            appBar: AppBar(
              leading: _tabIndex == 0
                  ? null
                  : IconButton(
                      tooltip: 'Αρχική',
                      icon: const Icon(Icons.arrow_back_ios_new_rounded, size: 19),
                      onPressed: () => setState(() => _tabIndex = 0),
                    ),
              titleSpacing: 4,
              bottom: PreferredSize(
                preferredSize: const Size.fromHeight(1),
                child: Container(height: 1, color: cs.outlineVariant),
              ),
              title: Text(
                _currentScreenTitle(),
                style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 16.5),
                overflow: TextOverflow.ellipsis,
              ),
              actions: [
                _buildTopDeviceSwitcher(ctx),
                IconButton(
                  tooltip: 'Theme',
                  icon: Icon(
                    _themeMode == ThemeMode.dark ? Icons.light_mode_outlined : Icons.dark_mode_outlined,
                    size: 20,
                  ),
                  onPressed: _toggleTheme,
                ),
                if (_tabIndex == 1)
                  IconButton(
                    icon: const Icon(Icons.add_comment_outlined, size: 20),
                    tooltip: t('new_chat'),
                    onPressed: () async {
                      await _client.newSession();
                      setState(() {
                        _messages.clear();
                        _streamingText = '';
                        _liveSteps.clear();
                        _lastDoneSummary = '';
                      });
                      _refreshSessionsAndRoutines();
                    },
                  ),
              ],
            ),
            body: IndexedStack(
              index: _tabIndex,
              children: [
                _buildHomeTab(ctx),
                _buildChatTab(ctx),
                _buildFilesTab(ctx),
                _buildAgendaTab(ctx),
                _buildSettingsTab(ctx),
              ],
            ),
            bottomNavigationBar: SafeArea(
              top: false,
              child: Padding(
                padding: const EdgeInsets.fromLTRB(12, 4, 12, 8),
                child: Container(
                  decoration: BoxDecoration(
                    color: Theme.of(ctx).navigationBarTheme.backgroundColor,
                    borderRadius: BorderRadius.circular(28),
                    border: Border.all(color: cs.outlineVariant, width: 1),
                    boxShadow: [
                      BoxShadow(
                        color: Colors.black.withOpacity(_themeMode == ThemeMode.dark ? 0.30 : 0.08),
                        blurRadius: 16,
                        offset: const Offset(0, 4),
                      ),
                    ],
                  ),
                  clipBehavior: Clip.antiAlias,
                  child: NavigationBar(
                    backgroundColor: Colors.transparent,
                    selectedIndex: _tabIndex,
                    onDestinationSelected: (idx) {
                      setState(() => _tabIndex = idx);
                      if (idx == 2) {
                        if (_client.usePcCore) {
                          _refreshPcProjects().then((_) => _refreshTree(_currentTreePath));
                        } else {
                          _refreshTree(_currentTreePath);
                        }
                      }
                      if (idx == 3) _refreshAgenda();
                    },
                    destinations: [
                      const NavigationDestination(
                        icon: Icon(Icons.home_outlined),
                        selectedIcon: Icon(Icons.home_rounded),
                        label: 'Αρχική',
                      ),
                      NavigationDestination(
                        icon: const Icon(Icons.chat_bubble_outline_rounded),
                        selectedIcon: const Icon(Icons.chat_bubble_rounded),
                        label: t('tab_chat'),
                      ),
                      NavigationDestination(
                        icon: const Icon(Icons.folder_outlined),
                        selectedIcon: const Icon(Icons.folder_rounded),
                        label: t('tab_files'),
                      ),
                      const NavigationDestination(
                        icon: Icon(Icons.task_alt_outlined),
                        selectedIcon: Icon(Icons.task_alt_rounded),
                        label: 'Εργασίες',
                      ),
                      NavigationDestination(
                        icon: const Icon(Icons.settings_outlined),
                        selectedIcon: const Icon(Icons.settings_rounded),
                        label: t('tab_settings'),
                      ),
                    ],
                  ),
                ),
              ),
            ),
          );
        },
      ),
    );
  }

}
