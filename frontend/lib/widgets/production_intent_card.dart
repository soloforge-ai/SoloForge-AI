import 'dart:convert';
import 'dart:typed_data';

import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';

import '../services/content_job_service.dart';
import 'product_promo_card.dart';

const kProductionIntentEnabled = bool.fromEnvironment(
  'SOLOFORGE_INTENT_PRODUCTION_ENABLED',
);

class ProductionIntentCard extends StatefulWidget {
  const ProductionIntentCard({super.key, required this.service});

  final ContentJobService service;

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
  final _files = <({String name, String role, String data})>[];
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
      _spoilerStatus = null;
      _error = null;
    });
  }

  Future<void> _run(Future<void> Function() action) async {
    if (_busy) return;
    setState(() {
      _busy = true;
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

  Future<void> _attach(String role) async {
    final files = await FilePicker.platform.pickFiles(
      type: FileType.image, allowMultiple: true, withData: true,
    );
    if (files == null || !mounted) return;
    if (_files.length + files.files.length > 4 ||
        files.files.any((file) => file.bytes == null || file.size > 4 * 1024 * 1024)) {
      throw const FormatException('Attach up to four still images, 4 MB per file.');
    }
    _files.addAll(files.files.map((file) => (
      name: file.name, role: role, data: base64Encode(file.bytes!),
    )));
    if (role == 'product_image') _priceFree = false;
    _changed();
  }

  Map<String, dynamic> _payload() {
    if (_source.text.trim().isEmpty) {
      throw const FormatException('Enter the original source text.');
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
          {'role': file.role, 'name': file.name, 'data_base64': file.data,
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
    _options = List<Map<String, dynamic>>.from(analysis['options'] as List);
    final source = analysis['source'] as Map?;
    _spoilerStatus = source?['spoiler'] as String?;
  }

  Future<void> _produce(Map<String, dynamic> body) async {
    final result = await widget.service.intentAction('produce', body: body);
    if (!mounted) return;
    if (result['state'] == 'BLOCKED') {
      _error = _explain(result['reasons']);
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

  @override
  void dispose() {
    for (final controller in [_source, _title, _facts, _evidence, _link, _reference]) {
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
    return Card(child: Padding(padding: const EdgeInsets.all(16), child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text('Create from your source', style: Theme.of(context).textTheme.titleLarge),
        _field(_source, 'Original text or excerpt', lines: 3),
        DropdownButtonFormField<String>(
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
          _field(_title, 'Product name'),
          _field(_facts, 'Supported facts (one per line)', lines: 2),
          _field(_evidence, 'Evidence for these facts'),
          _field(_link, 'Product or affiliate link (optional)'),
          Wrap(spacing: 8, children: [
            OutlinedButton(onPressed: _busy ? null : () => _run(() => _attach('product_image')),
                child: const Text('Attach product photos')),
            OutlinedButton(onPressed: _busy ? null : () => _run(() => _attach('screenshot')),
                child: const Text('Attach screenshots')),
          ]),
          Wrap(spacing: 8, children: [
            for (var i = 0; i < _files.length; i++)
              InputChip(label: Text(_files[i].name), onDeleted: _busy ? null : () {
                _files.removeAt(i);
                _priceFree = false;
                _changed();
              }),
          ]),
        ],
        if (_output == 'review_image') ...[
          CheckboxListTile(title: const Text('Exclude price from the output'),
            value: _noPrice, onChanged: _busy ? null : (value) { _noPrice = value!; _changed(); }),
          if (_noPrice) CheckboxListTile(title: const Text('My product photo shows no price'),
            value: _priceFree, onChanged: _busy ? null : (value) { _priceFree = value!; _changed(); }),
        ],
        FilledButton(onPressed: _busy ? null : () => _run(_submit),
          child: Text(_output == 'suggest' ? 'Suggest formats' : 'Produce requested output')),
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
                    _produce({..._submitted!, 'selection': option['id']})),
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
        if (_busy) const LinearProgressIndicator(),
        if (_error != null) Text(_error!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
      ],
    )));
  }
}
