import 'dart:convert';
import 'dart:typed_data';
import 'dart:ui' as ui;

import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';

import '../core/theme/app_theme.dart';
import '../services/content_job_service.dart';
import 'product_promo_card.dart';

const kProductionIntentEnabled = bool.fromEnvironment(
  'SOLOFORGE_INTENT_PRODUCTION_ENABLED',
);

class ProductionIntentCard extends StatefulWidget {
  const ProductionIntentCard({super.key, required this.service, this.filePicker});

  final ContentJobService service;
  final FilePicker? filePicker;

  @override
  State<ProductionIntentCard> createState() => _ProductionIntentCardState();
}

class _ProductionIntentCardState extends State<ProductionIntentCard> {
  static const _reasons = {
    'PRODUCT_IMAGE_REQUIRED': 'Attach an original product image.',
    'PRICE_FREE_IMAGE_REQUIRED': 'Confirm that the original image shows no price.',
    'GROUNDED_TITLE_AND_FACT_REQUIRED': 'Add a product name and at least one fact with evidence.',
    'UNSUPPORTED_OUTPUT': 'This format is not available for local production.',
    'SELECT_RECOMMENDATION': 'Choose an available output.',
    'PROVIDER_EXECUTION_UNAVAILABLE': 'This request requires an unavailable provider.',
    'PRIVATE_STORAGE_UNAVAILABLE': 'Private storage is unavailable.',
    'PRODUCT_PROMO_UNAVAILABLE': 'Local product clips are unavailable.',
    'RENDERER_UNAVAILABLE': 'The local video renderer is unavailable.',
    'INVALID_SOURCE_IMAGE': 'Select a valid still image or screenshot.',
    'INVALID_PRODUCTION_INPUT': 'Check the image and supported facts.',
  };

  final _source = TextEditingController();
  final _title = TextEditingController();
  final _facts = TextEditingController();
  final _evidence = TextEditingController();
  final _link = TextEditingController();
  final _reference = TextEditingController();
  final _screenshotDraft = TextEditingController();
  static const _fileLimit = 4;
  static const _byteLimit = 4 * 1024 * 1024;
  final _files = <({String name, String role, Uint8List bytes})>[];
  List<String> _attachmentErrors = [];
  Map<String, dynamic>? _grounded;
  Map<String, dynamic>? _screenshotText;
  String _progress = '';
  String _kind = 'general';
  String _output = 'suggest';
  bool _noPrice = false;
  bool _priceFree = false;
  bool _busy = false;
  String? _error;
  String? _spoilerStatus;
  Map<String, dynamic>? _submitted;
  List<Map<String, dynamic>> _options = [];
  List<Map<String, dynamic>> _saved = [];
  Uint8List? _image;

  void _changed() {
    setState(() {
      _submitted = null;
      _options = [];
      _grounded = null;
      _screenshotText = null;
      _spoilerStatus = null;
      _error = null;
    });
  }

  Future<void> _run(Future<void> Function() action, {String progress = 'Working…'}) async {
    if (_busy) return;
    setState(() {
      _busy = true;
      _progress = progress;
      _error = null;
    });
    try {
      await action();
    } catch (error) {
      if (mounted) _error = error.toString();
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  static bool _supportedHeader(Uint8List bytes) {
    bool starts(List<int> signature, [int offset = 0]) {
      if (bytes.length < offset + signature.length) return false;
      for (var i = 0; i < signature.length; i++) {
        if (bytes[offset + i] != signature[i]) return false;
      }
      return true;
    }
    return starts(const [0xff, 0xd8, 0xff]) ||
        starts(const [137, 80, 78, 71, 13, 10, 26, 10]) ||
        starts(const [82, 73, 70, 70]) && starts(const [87, 69, 66, 80], 8);
  }

  Future<String?> _rejectFile(PlatformFile file) async {
    final data = file.bytes;
    if (data == null || data.isEmpty) return 'could not read the file.';
    if (file.size > _byteLimit || data.length > _byteLimit) return 'exceeds 4 MB.';
    if (file.name.length > 255) return 'file name exceeds 255 characters.';
    if (!_supportedHeader(data)) return 'use JPEG, PNG or WebP.';
    const dimensionError = 'image dimensions are outside the allowed range.';
    bool validDimensions(int width, int height) =>
        width * height >= 256 && width * height <= 24000000;
    var checkedDimensions = false;
    var rejectedDimensions = false;
    try {
      final buffer = await ui.ImmutableBuffer.fromUint8List(data);
      final codec = await ui.instantiateImageCodecWithSize(buffer,
        getTargetSize: (width, height) {
          checkedDimensions = true;
          rejectedDimensions = !validDimensions(width, height);
          if (rejectedDimensions) throw const FormatException(dimensionError);
          return ui.TargetImageSize(width: width > 96 ? 96 : width);
        },
      );
      try {
        if (codec.frameCount != 1) return 'choose a still image.';
        final frame = await codec.getNextFrame();
        try {
          if (!checkedDimensions && !validDimensions(frame.image.width, frame.image.height)) {
            return dimensionError;
          }
        } finally {
          frame.image.dispose();
        }
      } finally {
        codec.dispose();
      }
    } catch (_) {
      return rejectedDimensions ? dimensionError : 'image could not be decoded.';
    }
    return null;
  }

  Future<void> _attach(String role) async {
    final result = await (widget.filePicker ?? FilePicker.platform).pickFiles(
      type: FileType.custom, allowedExtensions: const ['jpg', 'jpeg', 'png', 'webp'],
      allowMultiple: true, withData: true, readSequential: true,
    );
    if (result == null || !mounted) return;

    final errors = <String>[];
    var changed = false;
    for (final file in result.files) {
      final reason = _files.length >= _fileLimit
          ? 'the four-file limit is full.'
          : await _rejectFile(file);
      if (!mounted) return;
      if (reason != null) {
        errors.add('${file.name}: $reason');
        continue;
      }
      _files.add((name: file.name, role: role, bytes: file.bytes!));
      changed = true;
    }
    _attachmentErrors = errors;
    if (changed) {
      if (role == 'product_image') _priceFree = false;
      _changed();
    }
  }

  Map<String, dynamic> _payload() {
    if (_source.text.trim().isEmpty && _files.isEmpty && _link.text.trim().isEmpty) {
      throw const FormatException('Add original text, an image or a link.');
    }
    final facts = _facts.text.split('\n').map((line) => line.trim())
        .where((line) => line.isNotEmpty);
    if (facts.isNotEmpty && _evidence.text.trim().isEmpty) {
      throw const FormatException('Add evidence for the supplied facts.');
    }
    return {
      'text': _source.text,
      'kind': _kind,
      if (_title.text.trim().isNotEmpty) 'title': _title.text,
      if (_reference.text.trim().isNotEmpty) 'reference': _reference.text,
      'links': [if (_link.text.trim().isNotEmpty) _link.text.trim()],
      'facts': [
        for (final fact in facts) {'text': fact, 'evidence': _evidence.text},
      ],
      'attachments': [
        for (final file in _files)
          {'role': file.role, 'name': file.name, 'data_base64': base64Encode(file.bytes),
           'price_free': _priceFree && file.role == 'product_image'},
      ],
      if (_output != 'suggest')
        'command': {'output': _output, 'quantity': 1, 'no_price': _output == 'review_image' && _noPrice},
    };
  }

  String _explain(Object? raw) => (raw as List).map((reason) =>
      _reasons[reason] ?? reason.toString().replaceAll('_', ' ').toLowerCase()).join(' ');

  Future<void> _submit() async {
    final body = _payload();
    _image = null;
    if (_output != 'suggest') {
      await _produce(body);
      return;
    }
    final analysis = await widget.service.intentAction('analyze', body: body);
    if (!mounted) return;
    _submitted = body;
    final product = analysis['product'];
    _grounded = product is Map ? Map<String, dynamic>.from(product) : null;
    _setScreenshotText(analysis['screenshot_text']);
    _options = List<Map<String, dynamic>>.from(analysis['options'] as List);
    final source = analysis['source'] as Map?;
    _spoilerStatus = source?['spoiler'] as String?;
  }

  void _setScreenshotText(Object? screenshot) {
    _screenshotText = screenshot is Map ? Map<String, dynamic>.from(screenshot) : null;
    _screenshotDraft.text = _screenshotText?['text'] as String? ?? '';
  }

  Future<void> _produce(Map<String, dynamic> body) async {
    final result = await widget.service.intentAction('produce', body: body);
    if (!mounted) return;
    if (result['state'] == 'BLOCKED') {
      _error = _explain(result['reasons']);
      if (body.containsKey('command')) _setScreenshotText(result['screenshot_text']);
      return;
    }
    await _open(result);
  }

  Future<void> _open(Map<String, dynamic> result) async {
    final id = result['job_id'] as String;
    if (result['output'] == 'affiliate_clip') {
      await Navigator.of(context).push<void>(MaterialPageRoute(
        builder: (_) => ProductPromoPage(service: widget.service, jobId: id),
      ));
    } else {
      final image = await widget.service.intentImage(id, result['artifact_sha256'] as String);
      if (mounted) _image = image;
    }
  }

  Future<void> _useScreenshotText() async {
    final text = _screenshotDraft.text.trim();
    if (text.isEmpty) return;
    final combined = [_source.text, text].where((part) => part.isNotEmpty).join('\n');
    if (combined.length > 4000) {
      throw const FormatException('Keep the original source under 4,000 characters.');
    }
    _source.text = combined;
    _changed();
    await _submit();
  }

  @override
  void dispose() {
    for (final controller in [_source, _title, _facts, _evidence, _link, _reference, _screenshotDraft]) {
      controller.dispose();
    }
    super.dispose();
  }

  Widget _field(TextEditingController controller, String label, {int lines = 1}) =>
      TextField(controller: controller, enabled: !_busy, maxLines: lines,
        decoration: InputDecoration(labelText: label), onChanged: (_) => _changed());

  @override
  Widget build(BuildContext context) {
    final productFields = _kind == 'product' || _output != 'suggest';
    final theme = Theme.of(context);
    final enabled = _files.length < _fileLimit && !_busy;
    return Theme(
      data: theme.copyWith(
        colorScheme: theme.colorScheme.copyWith(
          primary: AshColors.boneWhite, onPrimary: AshColors.blackPlum,
          error: const Color(0xFFFFB3BF),
        ),
        inputDecorationTheme: theme.inputDecorationTheme.copyWith(
          labelStyle: const TextStyle(color: AshColors.smokeSilver),
          enabledBorder: const OutlineInputBorder(
            borderSide: BorderSide(color: AshColors.smokeSilver),
          ),
          focusedBorder: const OutlineInputBorder(
            borderSide: BorderSide(color: AshColors.boneWhite, width: 2),
          ),
        ),
      ),
      child: Card(child: Padding(padding: const EdgeInsets.all(16), child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text('Create from your source', style: Theme.of(context).textTheme.titleLarge),
        _field(_source, 'Original text or excerpt', lines: 3),
        DropdownButtonFormField<String>(
          isExpanded: true,
          initialValue: _kind,
          decoration: const InputDecoration(labelText: 'Source context'),
          items: const [
            DropdownMenuItem(value: 'general', child: Text('General')),
            DropdownMenuItem(value: 'product', child: Text('Product')),
            DropdownMenuItem(value: 'quote', child: Text('Novel quote')),
          ],
          onChanged: _busy ? null : (value) { _kind = value!; _changed(); },
        ),
        DropdownButtonFormField<String>(
          isExpanded: true,
          initialValue: _output,
          decoration: const InputDecoration(labelText: 'Requested output'),
          items: const [
            DropdownMenuItem(value: 'suggest', child: Text('Suggest formats')),
            DropdownMenuItem(value: 'review_image', child: Text('One product review image')),
            DropdownMenuItem(value: 'affiliate_clip', child: Text('One 15-second product clip')),
          ],
          onChanged: _busy ? null : (value) { _output = value!; _changed(); },
        ),
        if (_kind == 'quote') _field(_reference, 'Source or chapter (optional)'),
        if (productFields) ...[
          _field(_link, 'Product or affiliate link (optional)'),
          ExpansionTile(
            title: const Text('Add or correct product details'),
            children: [
              _field(_title, 'Product name'),
              _field(_facts, 'Supported facts (one per line)', lines: 2),
              _field(_evidence, 'Evidence for these facts'),
            ],
          ),
          Text('${_files.length}/$_fileLimit attachments · JPEG, PNG or WebP · up to 4 MB each'),
          const Text('The first product photo is used in the output.'),
          Wrap(spacing: 8, children: [
            OutlinedButton(onPressed: enabled ? () => _run(
              () => _attach('product_image'), progress: 'Checking product photos…') : null,
              child: const Text('Attach product photos')),
            OutlinedButton(onPressed: enabled ? () => _run(
              () => _attach('screenshot'), progress: 'Checking screenshots…') : null,
              child: const Text('Attach screenshots')),
          ]),
          Wrap(spacing: 8, runSpacing: 8, children: [
            for (var i = 0; i < _files.length; i++)
              InputChip(
                avatar: Image.memory(_files[i].bytes, width: 36, height: 36,
                  fit: BoxFit.contain, cacheWidth: 96),
                label: ConstrainedBox(
                  constraints: const BoxConstraints(maxWidth: 160),
                  child: Text(_files[i].name, overflow: TextOverflow.ellipsis),
                ),
                deleteButtonTooltipMessage: 'Remove ${_files[i].name}',
                onDeleted: _busy ? null : () {
                  final removed = _files.removeAt(i);
                  if (removed.role == 'product_image') _priceFree = false;
                  _attachmentErrors = [];
                  _changed();
                },
              ),
          ]),
          for (final message in _attachmentErrors) _errorText(message),
        ],
        if (_output == 'review_image') ...[
          CheckboxListTile(title: const Text('Exclude price from the output'),
            value: _noPrice, onChanged: _busy ? null : (value) { _noPrice = value!; _changed(); }),
          if (_noPrice) CheckboxListTile(title: const Text('My product photo shows no price'),
            value: _priceFree, onChanged: _busy ? null : (value) { _priceFree = value!; _changed(); }),
        ],
        FilledButton(
          style: FilledButton.styleFrom(
            foregroundColor: AshColors.boneWhite, backgroundColor: AshColors.deepIndigo,
            disabledForegroundColor: AshColors.smokeSilver, disabledBackgroundColor: AshColors.blackPlum,
            side: const BorderSide(color: AshColors.indigoMist),
          ),
          onPressed: _busy ? null : () => _run(
            _submit, progress: _output == 'suggest' ? 'Analyzing your source…' : 'Preparing your output…',
          ),
          child: Text(_output == 'suggest' ? 'Suggest formats' : 'Produce requested output'),
        ),
        if (_busy) ...[
          const LinearProgressIndicator(color: AshColors.boneWhite, backgroundColor: AshColors.deepIndigo),
          Semantics(liveRegion: true, child: Text(_progress)),
        ],
        if (_error != null) _errorText(_error!),
        if (_grounded case final product?) ...[
          if (product['title'] case final String title) Text(title),
          for (final fact in product['facts'] as List? ?? const [])
            Text((fact as Map)['text'] as String),
          if (product['affiliate_url'] case final String url) Text(url),
        ],
        if (_screenshotText case {'text': final String text, 'name': final name}) ...[
          if (text.isEmpty)
            Text('Text could not be read from ${name ?? "the first screenshot"}.'),
          if (text.isNotEmpty) ...[
            Text('Check and correct text read from ${name ?? "the first screenshot"}'),
            TextField(
              controller: _screenshotDraft,
              enabled: !_busy,
              maxLines: 4,
              decoration: const InputDecoration(labelText: 'Recognized screenshot text'),
            ),
            OutlinedButton(
              onPressed: _busy ? null : () => _run(
                _useScreenshotText, progress: 'Analyzing your checked source…',
              ),
              child: const Text('Use checked screenshot text'),
            ),
          ],
        ],
        if (_spoilerStatus != null)
          Text(switch (_spoilerStatus) {
            'safe' => 'Source marked spoiler-free',
            'contains_spoiler' => 'Source contains spoilers',
            _ => 'Spoiler status unknown',
          }),
        for (final option in _options)
          ListTile(
            title: Text(option['title'] as String),
            subtitle: Text('${option['reason']}\n${option['availability'] == 'SUPPORTED'
                ? 'Local production supported' : _explain(option['reasons'])}'),
            trailing: option['availability'] == 'SUPPORTED'
                ? TextButton(onPressed: _busy ? null : () => _run(() =>
                    _produce({..._submitted!, 'selection': option['id']}), progress: 'Preparing your output…'),
                    child: const Text('Use this format'))
                : null,
          ),
        if (_image != null) ...[
          SizedBox(height: 200, child: Image.memory(_image!, fit: BoxFit.contain)),
          OutlinedButton(onPressed: _busy ? null : () => _run(() async {
            await FilePicker.platform.saveFile(
              fileName: 'product-review.png', type: FileType.custom,
              allowedExtensions: ['png'], bytes: _image!,
            );
          }), child: const Text('Save review image')),
        ],
        TextButton(onPressed: _busy ? null : () => _run(() async {
          final jobs = await widget.service.intentAction('jobs');
          if (mounted) _saved = List<Map<String, dynamic>>.from(jobs['items'] as List);
        }), child: const Text('Saved outputs')),
        for (final item in _saved)
          ListTile(title: Text(item['title'] as String),
            onTap: _busy ? null : () => _run(() => _open(item))),
      ],
    ))));
  }

  Widget _errorText(String message) => Semantics(
    liveRegion: true,
    child: Container(
      padding: const EdgeInsets.all(8),
      color: AshColors.oxblood,
      child: Text(message, style: const TextStyle(color: Color(0xFFFFD9DF))),
    ),
  );
}
