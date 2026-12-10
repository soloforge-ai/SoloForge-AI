import 'dart:convert';

import 'package:file_picker/file_picker.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:share_plus/share_plus.dart';
import 'package:video_player/video_player.dart';

import '../services/content_job_service.dart';
import '../services/promo_preview.dart';

class ProductPromoPage extends StatelessWidget {
  const ProductPromoPage({super.key, required this.service, this.jobId});

  final ContentJobService service;
  final String? jobId;

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Product promo')),
    body: ListView(padding: const EdgeInsets.all(16), children: [
      ProductPromoCard(service: service, jobId: jobId),
    ]),
  );
}

/// The product profile of Content Job review/export, with no publishing actions.
class ProductPromoCard extends StatefulWidget {
  const ProductPromoCard({super.key, required this.service, this.jobId});
  final ContentJobService service;
  final String? jobId;
  @override
  State<ProductPromoCard> createState() => _ProductPromoCardState();
}

class _ProductPromoCardState extends State<ProductPromoCard> {
  final _title = TextEditingController();
  final _hook = TextEditingController();
  final _claim = TextEditingController();
  final _evidence = TextEditingController();
  final _cta = TextEditingController();
  Map<String, dynamic>? _job;
  List<dynamic> _saved = [];
  Uint8List? _image;
  Uint8List? _audio;
  VideoPlayerController? _player;
  Future<void> Function()? _releasePreview;
  String? _loadedHash;
  String? _previewHash;
  String? _error;
  bool _busy = false;
  bool _dirty = false;

  Map<String, dynamic>? get _promo => _job == null ? null :
      Map<String, dynamic>.from((_job!['content_package'] as Map)['local_promo'] as Map);
  String get _path => '${_job!['id']}/local-promo';
  bool get _intentJob => (_job?['content_package'] as Map?)?.containsKey('production_intent') == true;

  @override
  void initState() {
    super.initState();
    _run(() async {
      if (widget.jobId != null) {
        _accept(await widget.service.promoAction('${widget.jobId}/local-promo'));
        await _loadOriginal();
      } else {
        _saved = (await widget.service.promoAction('local-promo/jobs'))['items'] as List;
      }
    });
  }

  Future<void> _run(Future<void> Function() action) async {
    if (_busy) return;
    setState(() { _busy = true; _error = null; });
    try { await action(); } catch (error) { if (mounted) _error = '$error'; }
    finally { if (mounted) setState(() => _busy = false); }
  }

  void _accept(Map<String, dynamic> job) {
    _job = job;
    _dirty = false;
    final brief = _promo!['brief'] as Map;
    _title.text = brief['canonical_title'] as String;
    _hook.text = brief['hook'] as String;
    _cta.text = brief['cta'] as String;
    _claim.text = (brief['claims'] as List).join('\n');
    _evidence.text = ((brief['facts'] as List).first as Map)['evidence'] as String;
  }

  Future<void> _loadOriginal() async {
    _image = await widget.service.promoVideo(_job!['id'] as String,
        (_promo!['brief'] as Map)['source_sha256'] as String, original: true);
  }

  Future<void> _refreshRender() async {
    final job = await widget.service.promoAction(_path);
    if (!mounted) return;
    final refreshed = (job['content_package'] as Map)['local_promo'] as Map;
    if (refreshed['output_sha256'] != _promo!['output_sha256']) {
      await _clearPreview();
      if (!mounted) return;
    }
    final brief = refreshed['brief'] as Map;
    final previous = _promo!['brief'] as Map;
    if (brief['revision'] != previous['revision']) _audio = null;
    _accept(job);
    if (brief['source_sha256'] != previous['source_sha256'] || _image == null) {
      _image = null;
      await _loadOriginal();
    }
  }

  Future<void> _clearPreview() async {
    final player = _player;
    final release = _releasePreview;
    _player = null;
    _releasePreview = null;
    _loadedHash = null;
    _previewHash = null;
    try {
      await player?.dispose();
    } finally {
      await release?.call();
    }
  }

  Future<void> _pick(bool audio) async {
    final result = await FilePicker.platform.pickFiles(withData: true,
        type: audio ? FileType.audio : FileType.image);
    if (result == null) return;
    final bytes = result.files.single.bytes;
    if (bytes == null || bytes.length > (audio ? 32 : 20) * 1024 * 1024) {
      throw const FormatException('Select a bounded local file (image 20 MiB, audio 32 MiB).');
    }
    _dirty = true;
    if (audio) { _audio = bytes; } else { _image = bytes; }
  }

  Future<void> _save() async {
    if (_image == null) throw const FormatException('Select the original product image for this revision.');
    final claims = _claim.text.split('\n').map((s) => s.trim()).where((s) => s.isNotEmpty).toList();
    final body = <String, dynamic>{
      'canonical_title': _title.text, 'hook': _hook.text, 'claims': claims,
      'facts': claims.map((text) => {'text': text, 'evidence': _evidence.text}).toList(),
      'cta': _cta.text, 'image_base64': base64Encode(_image!),
      'audio_base64': _audio == null ? null : base64Encode(_audio!),
      'expected_revision': _promo == null ? 0 : (_promo!['brief'] as Map)['revision'],
    };
    await _clearPreview();
    _accept(await widget.service.promoAction(_job == null ? 'local-promo' : _path,
        method: _job == null ? 'POST' : 'PUT', body: body));
  }

  Future<void> _review({required bool finalVideo, required bool approved}) async {
    final p = _promo!;
    if (finalVideo && _previewHash != p['output_sha256']) {
      throw const FormatException('Play the current video before reviewing it.');
    }
    _accept(await widget.service.promoAction('$_path/${finalVideo ? 'review' : 'storyboard-review'}',
      method: 'POST', body: {
        'revision': (p['brief'] as Map)['revision'],
        'sha256': finalVideo ? _previewHash : p['snapshot_sha256'], 'approved': approved,
      }));
  }

  Future<void> _preview() async {
    final hash = _promo!['output_sha256'] as String;
    final bytes = await widget.service.promoVideo(_job!['id'] as String, hash);
    await _clearPreview();
    if (!mounted) return;
    final preview = await openPromoPreview(bytes);
    if (!mounted) {
      try {
        await preview.controller.dispose();
      } finally {
        await preview.release();
      }
      return;
    }
    _player = preview.controller;
    _releasePreview = preview.release;
    try {
      await preview.controller.initialize();
      if (!mounted) return;
      _loadedHash = hash;
      if (!kIsWeb) await _playPause();
    } catch (_) {
      await _clearPreview();
      rethrow;
    }
  }

  Future<void> _playPause() async {
    final player = _player!;
    if (player.value.isPlaying) {
      await player.pause();
    } else {
      await player.play();
      if (mounted && identical(player, _player)) _previewHash = _loadedHash;
    }
  }

  Future<void> _export(bool share) async {
    final bytes = await widget.service.promoVideo(_job!['id'] as String,
        _promo!['output_sha256'] as String, export: true);
    if (share) {
      await SharePlus.instance.share(ShareParams(files: [
        XFile.fromData(bytes, mimeType: 'video/mp4', name: 'product-promo.mp4'),
      ], fileNameOverrides: ['product-promo.mp4']));
    } else {
      await FilePicker.platform.saveFile(dialogTitle: 'Save reviewed MP4',
          fileName: 'product-promo.mp4', type: FileType.custom,
          allowedExtensions: ['mp4'], bytes: bytes);
    }
  }

  @override
  void dispose() {
    _clearPreview();
    for (final field in [_title, _hook, _claim, _evidence, _cta]) { field.dispose(); }
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final p = _promo;
    final ready = p?['state'] == 'READY';
    final reviewed = (p?['final_review'] as Map?)?['approved'] == true;
    Widget button(String label, Future<void> Function() action, {bool enabled = true}) =>
      OutlinedButton(onPressed: _busy || !enabled ? null : () => _run(action), child: Text(label));
    return Card(child: Padding(padding: const EdgeInsets.all(16), child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Text('Product promo · 15 seconds', style: Theme.of(context).textTheme.titleLarge),
        const Text('Original image, your supported claims, local motion. No AI calls or publishing.'),
        if (_saved.isNotEmpty && _job == null) DropdownButtonFormField<String>(
          hint: const Text('Resume a saved product promo'),
          items: _saved.map((row) => DropdownMenuItem<String>(value: row['id'] as String,
              child: Text(row['idea'] as String))).toList(),
          onChanged: _busy ? null : (id) { if (id != null) { _run(() async {
            _accept(await widget.service.promoAction('$id/local-promo'));
            await _loadOriginal();
          }); } },
        ),
        if (!_intentJob) ...[
          for (final entry in [(_title, 'Product name'), (_hook, 'Hook'),
            (_claim, 'Supported claims (one per line, up to 3)'),
            (_evidence, 'Evidence checked by you (label, specification or source)'), (_cta, 'CTA')])
            Padding(padding: const EdgeInsets.only(top: 8), child: TextField(controller: entry.$1,
              enabled: !_busy, onChanged: (_) => setState(() => _dirty = true), maxLines: entry.$1 == _claim ? 3 : 1,
              decoration: InputDecoration(labelText: entry.$2))),
          Wrap(spacing: 8, children: [
            button(_image == null ? 'Choose original image' : 'Replace selected image', () => _pick(false)),
            button(_audio == null ? 'Optional local narration' : 'Replace narration', () => _pick(true)),
            button('Use silence', () async { _audio = null; _dirty = true; }),
          ]),
          button(_job == null ? 'Create storyboard' : 'Save new revision (clears approvals)', _save),
        ],
        if (p != null) ...[
          Text('Revision ${(p['brief'] as Map)['revision']} · ${p['state']}'),
          if (!_intentJob)
            const Text('Review the saved storyboard below; unsaved form edits are not included.'),
          if (_image != null) SizedBox(height: 180, child: Image.memory(_image!, fit: BoxFit.contain)),
          for (final scene in (p['storyboard'] as Map)['scenes'] as List)
            ListTile(title: Text('${scene['start']}–${scene['end']}s · ${scene['role']}'),
                subtitle: Text(scene['text'] as String)),
          if (!_intentJob || (p['storyboard_approval'] as Map?)?['approved'] != true)
            button(_intentJob ? 'Approve storyboard and render' : 'Approve saved storyboard and claims',
              () => _review(finalVideo: false, approved: true), enabled: !_dirty && _image != null),
          if (!_intentJob || ['FAILED', 'RENDERING', 'DRAFT'].contains(p['state']) &&
              (p['storyboard_approval'] as Map?)?['approved'] == true)
          button(_intentJob ? 'Retry interrupted render' : 'Render locally', () async {
            await _clearPreview();
            _accept(await widget.service.promoAction('$_path/render', method: 'POST'));
          }, enabled: !_dirty && (p['storyboard_approval'] as Map?)?['approved'] == true),
          if (_intentJob || p['state'] == 'RENDERING' ||
              (p['storyboard_approval'] as Map?)?['approved'] == true)
            button('Refresh render status', _refreshRender, enabled: !_dirty),
        ],
        if (ready) ...[
          button(kIsWeb ? 'Load current MP4 preview' : 'Play current MP4 preview', _preview),
          if (_player?.value.isInitialized == true) ...[
            AspectRatio(aspectRatio: 9 / 16, child: VideoPlayer(_player!)),
            VideoProgressIndicator(_player!, allowScrubbing: true),
            button('Play / pause', _playPause),
          ],
          if (_previewHash != null) Text('Reviewed artifact: $_previewHash', style: Theme.of(context).textTheme.bodySmall),
          Wrap(spacing: 8, children: [
            button('Approve final video', () => _review(finalVideo: true, approved: true), enabled: !_dirty && _previewHash != null),
            button('Reject final video', () => _review(finalVideo: true, approved: false), enabled: !_dirty && _previewHash != null),
            button('Save MP4', () => _export(false), enabled: !_dirty && reviewed),
            if (!_intentJob) button('Share MP4', () => _export(true), enabled: !_dirty && reviewed),
          ]),
        ],
        if (_busy) const LinearProgressIndicator(),
        if (_error != null) Text(_error!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
      ],
    )));
  }
}
