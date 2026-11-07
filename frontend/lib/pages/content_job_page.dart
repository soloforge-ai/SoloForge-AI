import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:share_plus/share_plus.dart';

import '../core/theme/app_theme.dart';
import '../models/content_job.dart';
import '../services/content_job_service.dart';

class ContentQualityReview {
  const ContentQualityReview({
    required this.status,
    required this.reason,
    required this.matchedAnchors,
    required this.requiredAnchors,
    required this.available,
  });

  final String status;
  final String reason;
  final List<String> matchedAnchors;
  final List<String> requiredAnchors;
  final bool available;

  bool get blocksApproval =>
      available && (status == 'FAIL' || status == 'STALE');

  static ContentQualityReview fromJob(ContentJob job) {
    final raw = job.contentPackage['semantic_fidelity'];
    if (raw is! Map) {
      return const ContentQualityReview(
        status: 'NOT_AVAILABLE',
        reason: 'Semantic fidelity metadata is not available for this job.',
        matchedAnchors: [],
        requiredAnchors: [],
        available: false,
      );
    }

    List<String> strings(dynamic value) {
      if (value is! List) return const [];
      return value
          .map((item) => item.toString().trim())
          .where((item) => item.isNotEmpty)
          .toList(growable: false);
    }

    final status = raw['status']?.toString().trim().toUpperCase();

    return ContentQualityReview(
      status: status == null || status.isEmpty ? 'NOT_AVAILABLE' : status,
      reason: raw['reason']?.toString().trim().isNotEmpty == true
          ? raw['reason'].toString().trim()
          : 'No semantic fidelity reason was recorded.',
      matchedAnchors: strings(raw['matched_anchors']),
      requiredAnchors: strings(raw['required_anchors']),
      available: status != null && status.isNotEmpty,
    );
  }
}

class ContentJobPage extends StatefulWidget {
  const ContentJobPage({super.key, required this.job, this.service});

  final ContentJob job;
  final ContentJobService? service;

  @override
  State<ContentJobPage> createState() => _ContentJobPageState();
}

class _ContentJobPageState extends State<ContentJobPage> {
  late final ContentJobService _service;

  late ContentJob _job;
  late final TextEditingController _hook;
  late final TextEditingController _script;
  late final TextEditingController _caption;
  late final TextEditingController _cta;
  late final TextEditingController _visualPrompt;
  late final TextEditingController _motionPrompt;
  late final TextEditingController _productUrl;
  late final List<TextEditingController> _posts;
  bool _sequenceLoading = false;
  bool _sequenceLoaded = false;
  bool _syncingPosts = false;
  bool _allowSequencePop = false;

  bool _busy = false;
  bool _editing = false;
  String? _error;
  ContentFeedback? _feedback;
  ContentAssetPreview? _assetPreview;
  bool _exportingImage = false;
  bool _assetPreviewLoading = false;
  String? _assetPreviewError;
  Uint8List? _reviewImageBytes;
  bool _reviewImageDisplayed = false;
  int _previewRequest = 0;

  @override
  void initState() {
    super.initState();
    _job = widget.job;
    _service = widget.service ?? ContentJobService();
    _hook = TextEditingController(text: _job.hook ?? '');
    _script = TextEditingController(text: _job.script ?? '');
    _caption = TextEditingController(text: _job.caption ?? '');
    _cta = TextEditingController(text: _job.cta ?? '');
    _visualPrompt = TextEditingController(text: _job.visualPrompt ?? '');
    _motionPrompt = TextEditingController(text: _job.motionPrompt ?? '');
    _productUrl = TextEditingController(text: _initialProductUrl(_job));
    _posts = List.generate(5, (index) => TextEditingController(
      text: _job.posts.isEmpty ? '' : _job.posts[index].text,
    ));
    for (final controller in _posts) {
      controller.addListener(() {
        if (mounted && !_syncingPosts && _job.isTextSequence) setState(() {});
      });
    }
    if (_job.isTextSequence) {
      _reloadSequence();
    } else {
      _loadFeedback();
      _loadAssetPreview();
    }
  }

  bool get _requiresCeoReview =>
      _job.contentPackage['ceo_identity_required'] == true ||
      _job.contentPackage.containsKey('asset_forge_request') ||
      _job.contentPackage.containsKey('asset_forge_manifest');
  bool get _isCeoAssetReview => _requiresCeoReview &&
      _job.status == 'READY_FOR_REVIEW' && _job.assetStatus == 'READY';
  bool get _hasPreviewableAsset => _job.hasReadyMediaMetadata ||
      (_isCeoAssetReview && (_job.assetStoragePath?.isNotEmpty ?? false));

  Future<void> _loadAssetPreview() async {
    final request = ++_previewRequest;
    _reviewImageBytes = null;
    _reviewImageDisplayed = false;
    if (!_hasPreviewableAsset) {
      if (!mounted) return;
      setState(() {
        _assetPreview = null;
        _assetPreviewError = null;
        _assetPreviewLoading = false;
      });
      return;
    }

    setState(() {
      _assetPreviewLoading = true;
      _assetPreviewError = null;
    });

    try {
      final preview = await _service.getAssetPreview(_job.id);
      final bytes = _isCeoAssetReview ? await _service.downloadReviewImage(preview) : null;
      if (!mounted || request != _previewRequest) return;
      setState(() {
        _assetPreview = preview;
        _reviewImageBytes = bytes;
      });
    } catch (error) {
      if (!mounted || request != _previewRequest) return;
      setState(() {
        _assetPreview = null;
        _assetPreviewError =
            error.toString().replaceFirst('Exception: ', '');
      });
    } finally {
      if (mounted && request == _previewRequest) setState(() => _assetPreviewLoading = false);
    }
  }

  Future<void> _loadFeedback() async {
    try {
      final feedback = await _service.getPerformanceFeedback(_job.id);
      if (!mounted) return;
      setState(() => _feedback = feedback);
    } catch (_) {
      // Feedback is advisory and must never block the content workflow.
    }
  }

  @override
  void dispose() {
    _hook.dispose();
    _script.dispose();
    _caption.dispose();
    _cta.dispose();
    _visualPrompt.dispose();
    _motionPrompt.dispose();
    _productUrl.dispose();
    for (final controller in _posts) { controller.dispose(); }
    super.dispose();
  }

  String _initialProductUrl(ContentJob job) {
    final grounding = job.contentPackage['product_grounding'];
    if (grounding is Map) {
      final affiliate = grounding['affiliate_url']?.toString().trim();
      if (affiliate != null && affiliate.isNotEmpty) return affiliate;
      final product = grounding['product_url']?.toString().trim();
      if (product != null && product.isNotEmpty) return product;
    }

    final candidates = <String>[
      job.idea,
      job.caption ?? '',
      job.contentPackage['comment_text']?.toString() ?? '',
    ];
    final pattern = RegExp(r'https://[^\s]+');
    for (final candidate in candidates) {
      for (final match in pattern.allMatches(candidate)) {
        final value = match.group(0)?.trim();
        if (value != null &&
            (value.contains('shopee.co.th') || value.contains('shopee.com'))) {
          return value;
        }
      }
    }
    return '';
  }

  void _syncControllers(ContentJob job) {
    _hook.text = job.hook ?? '';
    _script.text = job.script ?? '';
    _caption.text = job.caption ?? '';
    _cta.text = job.cta ?? '';
    _visualPrompt.text = job.visualPrompt ?? '';
    _motionPrompt.text = job.motionPrompt ?? '';
    if (_productUrl.text.trim().isEmpty) {
      _productUrl.text = _initialProductUrl(job);
    }
  }

  Future<void> _run(Future<ContentJob> Function() action) async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final updated = await action();
      if (!mounted) return;
      setState(() {
        _job = updated;
        _editing = false;
      });
      _syncControllers(updated);
      await _loadAssetPreview();
    } catch (error) {
      if (!mounted) return;
      setState(() {
        _error = error.toString().replaceFirst('Exception: ', '');
      });
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _save() => _run(
        () => _service.updateDraft(
          _job.id,
          hook: _hook.text.trim(),
          script: _script.text.trim(),
          caption: _caption.text.trim(),
          cta: _cta.text.trim(),
          visualPrompt: _visualPrompt.text.trim(),
          motionPrompt: _motionPrompt.text.trim(),
        ),
      );

  Future<void> _copyCaption() async {
    final caption = _caption.text.trim();
    if (caption.isEmpty) return;
    try {
      await Clipboard.setData(ClipboardData(text: caption));
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('Caption copied')),
        );
      }
    } catch (_) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('Could not copy caption')),
        );
      }
    }
  }

  static const MethodChannel _galleryChannel = MethodChannel('soloforge.ai/gallery');

  Future<void> _handleImageExport({required bool saveToGallery}) async {
    final preview = _assetPreview;
    if (preview == null || preview.mediaType != 'image' || _exportingImage) return;
    setState(() => _exportingImage = true);
    try {
      final Uint8List bytes = await _service.downloadReadyImage(preview);
      final png = bytes[0] == 0x89;
      final fileName = 'soloforge-${_job.id}.${png ? 'png' : 'jpg'}';
      final mimeType = png ? 'image/png' : 'image/jpeg';
      if (saveToGallery) {
        if (kIsWeb || defaultTargetPlatform != TargetPlatform.android) {
          throw UnsupportedError('Direct Gallery save is supported on Android only.');
        }
        await _galleryChannel.invokeMethod<bool>('saveImage', {
          'bytes': bytes,
          'fileName': fileName,
          'mimeType': mimeType,
        });
        if (mounted) {
          ScaffoldMessenger.of(context).showSnackBar(
            const SnackBar(content: Text('Image saved to Gallery')),
          );
        }
      } else {
        await SharePlus.instance.share(ShareParams(
          files: [XFile.fromData(bytes, mimeType: mimeType, name: fileName)],
          fileNameOverrides: [fileName],
        ));
      }
    } catch (error) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(
          content: Text('Image export unavailable: $error'),
        ));
      }
    } finally {
      if (mounted) setState(() => _exportingImage = false);
    }
  }

  Future<void> _approve() => _isCeoAssetReview
      ? _reviewCeoAsset(true) : _run(() => _service.approve(_job.id));

  Future<void> _reviewCeoAsset(bool approved) async {
    final bytes = _reviewImageBytes;
    final preview = _assetPreview;
    if (!_isCeoAssetReview || !_reviewImageDisplayed || bytes == null || preview == null) return;
    await _run(() => _service.reviewAsset(_job.id,
        preview: preview, displayedImage: bytes, approved: approved));
  }

  Future<void> _resolveProduct() async {
    final url = _productUrl.text.trim();
    if (url.isEmpty) {
      setState(() => _error = 'Enter a Shopee product URL first.');
      return;
    }
    await _run(() => _service.resolveProduct(_job.id, url: url));
  }

  Future<void> _continuePipeline() =>
      _run(() => _service.continuePipeline(_job.id));

  Future<void> _regenerate() async {
    final confirmed = await showDialog<bool>(
          context: context,
          builder: (context) => AlertDialog(
            title: const Text('Regenerate draft?'),
            content: const Text(
              'Generated text and prompts will be cleared. The content brief and queue metadata will be kept.',
            ),
            actions: [
              TextButton(
                onPressed: () => Navigator.pop(context, false),
                child: const Text('Cancel'),
              ),
              FilledButton(
                onPressed: () => Navigator.pop(context, true),
                child: const Text('Regenerate'),
              ),
            ],
          ),
        ) ??
        false;
    if (!confirmed || !mounted) return;
    await _run(() => _service.regenerate(_job.id));
  }

  bool get _canEdit =>
      _job.status == 'READY_FOR_REVIEW' || _job.status == 'BACKLOG' ||
      (_job.isTextSequence && _job.status == 'GENERATION_FAILED' && _job.posts.length == 5);

  bool get _sequenceDirty => List.generate(5, (index) {
    final original = _job.posts;
    return _posts[index].text != (original.isEmpty ? '' : original[index].text);
  }).any((changed) => changed);

  void _syncPosts(ContentJob job) {
    _syncingPosts = true;
    try {
      final posts = job.posts;
      for (var index = 0; index < 5; index++) {
        _posts[index].text = posts.isEmpty ? '' : posts[index].text;
      }
    } finally {
      _syncingPosts = false;
    }
  }

  Future<bool> _confirmDiscard() async {
    if (!_sequenceDirty) return true;
    return await showDialog<bool>(context: context, builder: (context) => AlertDialog(
      title: const Text('Discard unsaved edits?'),
      content: const Text('Your latest edits have not been saved.'),
      actions: [
        TextButton(onPressed: () => Navigator.pop(context, false), child: const Text('Keep editing')),
        TextButton(onPressed: () => Navigator.pop(context, true), child: const Text('Discard')),
      ],
    )) ?? false;
  }

  Future<void> _reloadSequence() async {
    if (_busy || _sequenceLoading || !await _confirmDiscard() || !mounted) return;
    setState(() { _sequenceLoading = true; _error = null; });
    try {
      final latest = await _service.getJob(_job.id);
      if (!latest.isTextSequence || latest.contentSpec == null || latest.draftRevision == null ||
          (latest.contentPackage.containsKey('posts') && latest.posts.isEmpty)) {
        throw const FormatException('Draft is incomplete or invalid. Reload or contact support.');
      }
      if (!mounted) return;
      _syncPosts(latest);
      setState(() { _job = latest; _sequenceLoaded = true; });
    } catch (error) {
      if (mounted) setState(() => _error = error.toString().replaceFirst('Exception: ', ''));
    } finally {
      if (mounted) setState(() => _sequenceLoading = false);
    }
  }

  Future<void> _saveSequence() async {
    if (_busy || !_sequenceLoaded || _sequenceLoading) return;
    setState(() { _busy = true; _error = null; });
    try {
      final posts = ContentPost.parseSequence(List.generate(5,
        (index) => {'position': index + 1, 'text': _posts[index].text.trim()}));
      final revision = _job.draftRevision;
      if (revision == null) throw const FormatException('Reload the draft before saving.');
      final saved = await _service.updateSequenceDraft(_job.id,
        posts: posts, expectedRevision: revision);
      if (!saved.isTextSequence || saved.contentSpec == null || saved.posts.length != 5 ||
          saved.draftRevision != revision + 1) {
        throw const FormatException('Could not verify the saved draft. Your edits are kept; reload to check.');
      }
      if (!mounted) return;
      _syncPosts(saved);
      setState(() => _job = saved);
      ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Draft saved')));
    } catch (error) {
      if (mounted) setState(() => _error = error.toString().replaceFirst('Exception: ', ''));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _copyPost(int index) async {
    try {
      await Clipboard.setData(ClipboardData(text: _posts[index].text));
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text('Post ${index + 1} copied')));
    } catch (_) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('Could not copy post. Please retry.')));
    }
  }

  Widget _buildSequencePage() => PopScope(
    canPop: _allowSequencePop || (!_sequenceDirty && !_busy && !_sequenceLoading),
    onPopInvokedWithResult: (didPop, _) async {
      if (didPop || _busy || _sequenceLoading) return;
      if (!await _confirmDiscard() || !mounted) return;
      setState(() => _allowSequencePop = true);
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted) Navigator.of(context).pop();
      });
    },
    child: Scaffold(
      appBar: AppBar(title: const Text('Threads draft'), actions: [
        IconButton(key: const Key('reload-sequence'), tooltip: 'Reload draft',
          onPressed: _busy || _sequenceLoading ? null : _reloadSequence,
          icon: const Icon(Icons.refresh)),
      ]),
      body: ListView(padding: const EdgeInsets.all(16), children: [
        const Text('Threads · @aiaize · Text Only · 5 connected posts'),
        Text(_job.idea),
        Text('Status: ${_job.status}'),
        if (_sequenceDirty) const Text('Unsaved changes'),
        if (_sequenceLoading || _busy) const LinearProgressIndicator(),
        if (_error != null) Text(_error!, key: const Key('sequence-error'),
          style: const TextStyle(color: AshColors.mutedRose)),
        if (_job.status == 'GENERATION_FAILED')
          const Text('Generation failed. Your previous draft is preserved.'),
        if (_job.posts.isEmpty && _sequenceLoaded)
          const Text('No generated sequence yet. Real generation is currently locked.'),
        for (var index = 0; index < 5; index++) Card(child: Padding(
          padding: const EdgeInsets.all(12),
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Text('Post ${index + 1} of 5'),
            TextField(key: Key('post-editor-${index + 1}'), controller: _posts[index],
              enabled: _sequenceLoaded && _canEdit && !_busy && !_sequenceLoading,
              minLines: 2, maxLines: null,
              decoration: InputDecoration(labelText: 'Post ${index + 1} text',
                helperText: '${_posts[index].text.runes.length}/500 characters')),
            OutlinedButton.icon(key: Key('copy-post-${index + 1}'),
              onPressed: !_sequenceLoaded || _sequenceLoading || _posts[index].text.trim().isEmpty
                ? null : () => _copyPost(index),
              icon: const Icon(Icons.copy), label: Text('Copy post ${index + 1}')),
          ]),
        )),
        if (_canEdit) FilledButton.icon(key: const Key('save-sequence'),
          onPressed: !_sequenceLoaded || _busy || _sequenceLoading || !_sequenceDirty ? null : _saveSequence,
          icon: const Icon(Icons.save_outlined), label: const Text('Save Draft')),
      ]),
    ),
  );

  ContentQualityReview get _qualityReview =>
      ContentQualityReview.fromJob(_job);

  bool get _canResolveProduct =>
      const {'BACKLOG', 'READY_FOR_REVIEW'}.contains(_job.status);
  bool get _canApprove =>
      _job.status == 'READY_FOR_REVIEW' && !_qualityReview.blocksApproval;

  bool get _canContinue => const {
        'APPROVED',
        'ASSET_QUEUED',
        'ASSET_READY',
        'AUDIO_READY',
      }.contains(_job.status);

  bool get _canRegenerate => const {
        'BACKLOG',
        'READY_FOR_REVIEW',
        'GENERATION_FAILED',
        'SELECTED',
      }.contains(_job.status);

  @override
  Widget build(BuildContext context) {
    if (_job.isTextSequence) return _buildSequencePage();
    return PopScope(
      onPopInvokedWithResult: (_, _) {},
      child: Scaffold(
        appBar: AppBar(
          title: Text(_job.contentId),
          actions: [
            if (_canEdit)
              IconButton(
                tooltip: _editing ? 'Cancel edit' : 'Edit draft',
                onPressed: _busy
                    ? null
                    : () => setState(() => _editing = !_editing),
                icon: Icon(_editing ? Icons.close : Icons.edit_outlined),
              ),
          ],
        ),
        body: ListView(
          padding: const EdgeInsets.all(16),
          children: [
            Text(_job.idea, style: Theme.of(context).textTheme.headlineSmall),
            const SizedBox(height: 12),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                _Chip(label: _job.status),
                _Chip(
                  label: 'MiniBoss ${_job.score?.toStringAsFixed(0) ?? '-'}',
                ),
                _Chip(label: _job.publishPlatform),
                _Chip(label: _job.format),
                _Chip(label: _job.priority),
                if (_job.pipelineRoute != '-')
                  _Chip(label: 'Route ${_job.pipelineRoute}'),
                if (_job.assetStatus != '-')
                  _Chip(label: 'Asset ${_job.assetStatus}'),
                if (_job.publishStatus.isNotEmpty)
                  _Chip(label: 'Publish ${_job.publishStatus}'),
              ],
            ),
            if (_job.status == 'READY_TO_PUBLISH' ||
                _job.readinessGroup == ContentReadinessGroup.pendingReconciliation ||
                _job.readinessGroup == ContentReadinessGroup.needsRepair) ...[
              const SizedBox(height: 12),
              Card(child: Padding(
                padding: const EdgeInsets.all(12),
                child: Text(_job.readinessReason),
              )),
            ],
            if (_job.blocker != null) ...[
              const SizedBox(height: 12),
              Card(
                child: Padding(
                  padding: const EdgeInsets.all(12),
                  child: Row(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      const Icon(Icons.warning_amber_rounded),
                      const SizedBox(width: 8),
                      Expanded(child: Text(_job.blocker!)),
                    ],
                  ),
                ),
              ),
            ],
            if (_error != null) ...[
              const SizedBox(height: 12),
              Card(
                child: Padding(
                  padding: const EdgeInsets.all(12),
                  child: Text(
                    _error!,
                    style: const TextStyle(color: AshColors.mutedRose),
                  ),
                ),
              ),
            ],
            if (_busy) ...[
              const SizedBox(height: 12),
              const LinearProgressIndicator(),
            ],
            if (_hasPreviewableAsset ||
                _assetPreviewLoading ||
                _assetPreviewError != null) ...[
              const SizedBox(height: 16),
              _AssetPreviewCard(
                preview: _assetPreview,
                loading: _assetPreviewLoading,
                error: _assetPreviewError,
                onRetry: _loadAssetPreview,
                imageBytes: _reviewImageBytes,
                onImageDisplayed: (displayedBytes) {
                  if (mounted && !_reviewImageDisplayed && identical(_reviewImageBytes, displayedBytes) && !_assetPreviewLoading) {
                    setState(() => _reviewImageDisplayed = true);
                  }
                },
              ),
            ],
            if (_caption.text.trim().isNotEmpty)
              OutlinedButton.icon(
                key: const Key('copy-caption'),
                onPressed: _copyCaption,
                icon: const Icon(Icons.copy),
                label: const Text('Copy Caption'),
              ),
            if (_assetPreview?.mediaType == 'image' && _hasPreviewableAsset) ...[
              OutlinedButton.icon(
                key: const Key('save-ready-image'),
                onPressed: _exportingImage ? null : () => _handleImageExport(saveToGallery: true),
                icon: const Icon(Icons.download_outlined),
                label: Text(_exportingImage ? 'Preparing image...' : 'Save Image'),
              ),
              OutlinedButton.icon(
                key: const Key('share-ready-image'),
                onPressed: _exportingImage ? null : () => _handleImageExport(saveToGallery: false),
                icon: const Icon(Icons.share_outlined),
                label: const Text('Share Image'),
              ),
            ],
            const SizedBox(height: 16),
            _ContentQualityReviewCard(
              idea: _job.idea,
              hook: _hook.text,
              caption: _caption.text,
              provider: _job.generatorProvider,
              model: _job.generatorModel,
              review: _qualityReview,
            ),
            const SizedBox(height: 4),
            _DraftField(
              title: 'Hook',
              controller: _hook,
              editing: _editing,
              maxLines: 4,
            ),
            _DraftField(
              title: 'Script',
              controller: _script,
              editing: _editing,
              maxLines: 12,
            ),
            _DraftField(
              title: 'Caption',
              controller: _caption,
              editing: _editing,
              maxLines: 8,
            ),
            _DraftField(
              title: 'CTA',
              controller: _cta,
              editing: _editing,
              maxLines: 4,
            ),
            _DraftField(
              title: 'Visual Prompt',
              controller: _visualPrompt,
              editing: _editing,
              maxLines: 8,
            ),
            _DraftField(
              title: 'Motion Prompt',
              controller: _motionPrompt,
              editing: _editing,
              maxLines: 8,
            ),
            _ReadOnlySection(title: 'Goal', value: _job.goal),
            _ReadOnlySection(
              title: 'Pipeline Route',
              value: _job.pipelineRoute,
            ),
            _ReadOnlySection(
              title: 'Asset Status',
              value: _job.assetStatus,
            ),
            if (_canResolveProduct || _job.contentPackage['product_grounding'] is Map)
              _ProductResolverCard(
                job: _job,
                controller: _productUrl,
                busy: _busy,
                onResolve: _resolveProduct,
              ),
            if (_job.publoraPostId != null)
              _ReadOnlySection(
                title: 'Publora Post',
                value: _job.publoraPostId,
              ),
            if (_job.scheduledTime != null)
              _ReadOnlySection(
                title: 'Scheduled',
                value: _job.scheduledTime!.toLocal().toString(),
              ),
            if (_job.publishedAt != null)
              _ReadOnlySection(
                title: 'Published',
                value: _job.publishedAt!.toLocal().toString(),
              ),
            _ReadOnlySection(
              title: 'MiniBoss Reason',
              value: _job.scoreReason,
            ),
            if (_feedback != null)
              Card(
                margin: const EdgeInsets.only(bottom: 12),
                child: Padding(
                  padding: const EdgeInsets.all(14),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      const Text(
                        'Performance Feedback',
                        style: TextStyle(
                          color: AshColors.mutedRose,
                          fontWeight: FontWeight.w800,
                        ),
                      ),
                      const SizedBox(height: 8),
                      Text(
                        _feedback!.state == 'READY'
                            ? '${_feedback!.automationAction.replaceAll('_', ' ')} · advisory score ${_feedback!.scoreAdjustment >= 0 ? '+' : ''}${_feedback!.scoreAdjustment}'
                            : 'Collect more data · ${_feedback!.sampleSize}/${_feedback!.minimumSampleSize} comparable series',
                      ),
                      if (_feedback!.reasons.isNotEmpty) ...[
                        const SizedBox(height: 6),
                        Text(
                          _feedback!.reasons.join(' · '),
                          style: const TextStyle(color: AshColors.smokeSilver),
                        ),
                      ],
                      const SizedBox(height: 6),
                      const Text(
                        'Advisory only — this does not auto-publish or override the deterministic MiniBoss decision.',
                        style: TextStyle(
                          color: AshColors.smokeSilver,
                          fontSize: 12,
                        ),
                      ),
                    ],
                  ),
                ),
              ),
            const SizedBox(height: 6),
            if (_editing)
              FilledButton.icon(
                onPressed: _busy ? null : _save,
                icon: const Icon(Icons.save_outlined),
                label: const Text('Save Draft'),
              ),
            if (!_editing) ...[
              if (_job.status == 'READY_FOR_REVIEW' &&
                  _qualityReview.blocksApproval) ...[
                Card(
                  margin: const EdgeInsets.only(bottom: 8),
                  child: Padding(
                    padding: const EdgeInsets.all(12),
                    child: Row(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        const Icon(
                          Icons.block_outlined,
                          color: AshColors.mutedRose,
                        ),
                        const SizedBox(width: 8),
                        Expanded(
                          child: Text(
                            _qualityReview.status == 'STALE'
                                ? 'Approval blocked: draft changed after AI generation. Regenerate to run semantic QA again.'
                                : 'Approval blocked: generated content failed semantic fidelity QA.',
                            style: const TextStyle(
                              color: AshColors.mutedRose,
                              fontWeight: FontWeight.w700,
                            ),
                          ),
                        ),
                      ],
                    ),
                  ),
                ),
              ],
              if (_canApprove)
                FilledButton.icon(
                  onPressed: _busy || (_isCeoAssetReview && !_reviewImageDisplayed) ? null : _approve,
                  icon: const Icon(Icons.check_circle_outline),
                  label: Text(_isCeoAssetReview ? 'Approve CEO image' : 'Approve'),
                ),
              if (_isCeoAssetReview)
                OutlinedButton.icon(
                  onPressed: _busy || !_reviewImageDisplayed ? null : () => _reviewCeoAsset(false),
                  icon: const Icon(Icons.cancel_outlined),
                  label: const Text('Reject CEO image'),
                ),
              if (_job.status == 'READY_FOR_REVIEW') const SizedBox(height: 8),
              if (_canRegenerate)
                OutlinedButton.icon(
                  onPressed: _busy ? null : _regenerate,
                  icon: const Icon(Icons.refresh),
                  label: const Text('Regenerate'),
                ),
              if (_canContinue) ...[
                const SizedBox(height: 14),
                FilledButton.icon(
                  onPressed: _busy ? null : _continuePipeline,
                  icon: const Icon(Icons.play_circle_outline),
                  label: const Text('Continue Pipeline'),
                ),
              ],
            ],
          ],
        ),
      ),
    );
  }
}

class _AssetPreviewCard extends StatelessWidget {
  const _AssetPreviewCard({
    required this.preview,
    required this.loading,
    required this.error,
    required this.onRetry,
    this.imageBytes,
    this.onImageDisplayed,
  });

  final ContentAssetPreview? preview;
  final bool loading;
  final String? error;
  final VoidCallback onRetry;
  final Uint8List? imageBytes;
  final ValueChanged<Uint8List>? onImageDisplayed;

  @override
  Widget build(BuildContext context) {
    return Card(
      margin: EdgeInsets.zero,
      clipBehavior: Clip.antiAlias,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          const Padding(
            padding: EdgeInsets.fromLTRB(14, 14, 14, 8),
            child: Row(
              children: [
                Icon(
                  Icons.image_outlined,
                  size: 20,
                  color: AshColors.mutedRose,
                ),
                SizedBox(width: 7),
                Text(
                  'Generated Asset Preview',
                  style: TextStyle(
                    color: AshColors.mutedRose,
                    fontWeight: FontWeight.w900,
                  ),
                ),
              ],
            ),
          ),
          if (loading)
            const Padding(
              padding: EdgeInsets.all(20),
              child: Center(child: CircularProgressIndicator()),
            )
          else if (error != null)
            Padding(
              padding: const EdgeInsets.fromLTRB(14, 8, 14, 14),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    'Preview unavailable: $error',
                    style: const TextStyle(color: AshColors.smokeSilver),
                  ),
                  const SizedBox(height: 8),
                  OutlinedButton.icon(
                    onPressed: onRetry,
                    icon: const Icon(Icons.refresh),
                    label: const Text('Retry Preview'),
                  ),
                ],
              ),
            )
          else if (imageBytes != null)
            Image.memory(
              imageBytes!, fit: BoxFit.contain,
              frameBuilder: (context, child, frame, syncLoaded) {
                if (frame != null) {
                  WidgetsBinding.instance.addPostFrameCallback((_) => onImageDisplayed?.call(imageBytes!));
                }
                return child;
              },
              errorBuilder: (context, error, stack) => const Text('The CEO image could not be displayed. Refresh the preview.'),
            )
          else if (preview?.mediaType == 'image')
            Image.network(
              preview!.url,
              fit: BoxFit.contain,
              loadingBuilder: (context, child, progress) {
                if (progress == null) return child;
                return const SizedBox(
                  height: 220,
                  child: Center(child: CircularProgressIndicator()),
                );
              },
              errorBuilder: (context, _, _) => Padding(
                padding: const EdgeInsets.fromLTRB(14, 8, 14, 14),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    const Text(
                      'The generated image could not be displayed.',
                      style: TextStyle(color: AshColors.smokeSilver),
                    ),
                    const SizedBox(height: 8),
                    OutlinedButton.icon(
                      onPressed: onRetry,
                      icon: const Icon(Icons.refresh),
                      label: const Text('Refresh Preview'),
                    ),
                  ],
                ),
              ),
            )
          else if (preview != null)
            const Padding(
              padding: EdgeInsets.fromLTRB(14, 8, 14, 14),
              child: Text(
                'Video asset is ready. Video playback preview is not included in this image-preview task.',
                style: TextStyle(color: AshColors.smokeSilver),
              ),
            ),
          if (preview != null)
            Padding(
              padding: const EdgeInsets.fromLTRB(14, 10, 14, 14),
              child: Text(
                '${preview!.pipelineRoute ?? 'Asset'} · ${preview!.assetStatus ?? 'READY'}',
                style: const TextStyle(
                  color: AshColors.smokeSilver,
                  fontSize: 12,
                ),
              ),
            ),
        ],
      ),
    );
  }
}

class _ContentQualityReviewCard extends StatelessWidget {
  const _ContentQualityReviewCard({
    required this.idea,
    required this.hook,
    required this.caption,
    required this.provider,
    required this.model,
    required this.review,
  });

  final String idea;
  final String hook;
  final String caption;
  final String? provider;
  final String? model;
  final ContentQualityReview review;

  String get _statusLabel {
    if (!review.available) return 'Not available';
    if (review.status == 'PASS') return 'PASS';
    if (review.status == 'FAIL') return 'FAIL';
    if (review.status == 'STALE') return 'Needs recheck';
    return review.status;
  }

  @override
  Widget build(BuildContext context) {
    final generated = [
      if (hook.trim().isNotEmpty) 'Hook: ${hook.trim()}',
      if (caption.trim().isNotEmpty) 'Caption: ${caption.trim()}',
    ].join('\n\n');

    return Card(
      margin: const EdgeInsets.only(bottom: 12),
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text(
              'Content Quality Review',
              style: TextStyle(
                color: AshColors.mutedRose,
                fontWeight: FontWeight.w900,
              ),
            ),
            const SizedBox(height: 12),
            const Text(
              'Original Idea',
              style: TextStyle(fontWeight: FontWeight.w800),
            ),
            const SizedBox(height: 5),
            Text(idea.trim().isEmpty ? '—' : idea.trim()),
            const SizedBox(height: 12),
            const Text(
              'Generated Content',
              style: TextStyle(fontWeight: FontWeight.w800),
            ),
            const SizedBox(height: 5),
            Text(generated.isEmpty ? '—' : generated),
            const SizedBox(height: 12),
            Row(
              children: [
                const Text(
                  'Semantic Fidelity',
                  style: TextStyle(fontWeight: FontWeight.w800),
                ),
                const SizedBox(width: 8),
                _Chip(label: _statusLabel),
              ],
            ),
            const SizedBox(height: 6),
            Text(
              review.reason,
              style: const TextStyle(color: AshColors.smokeSilver),
            ),
            if (review.requiredAnchors.isNotEmpty) ...[
              const SizedBox(height: 7),
              Text(
                'Required: ${review.requiredAnchors.join(', ')}',
                style: const TextStyle(
                  color: AshColors.smokeSilver,
                  fontSize: 12,
                ),
              ),
            ],
            if (review.matchedAnchors.isNotEmpty) ...[
              const SizedBox(height: 3),
              Text(
                'Matched: ${review.matchedAnchors.join(', ')}',
                style: const TextStyle(
                  color: AshColors.smokeSilver,
                  fontSize: 12,
                ),
              ),
            ],
            if ((provider?.trim().isNotEmpty ?? false) ||
                (model?.trim().isNotEmpty ?? false)) ...[
              const SizedBox(height: 7),
              Text(
                'Generated by ${provider?.trim().isNotEmpty == true ? provider!.trim() : 'unknown'}'
                '${model?.trim().isNotEmpty == true ? ' · ${model!.trim()}' : ''}',
                style: const TextStyle(
                  color: AshColors.smokeSilver,
                  fontSize: 12,
                ),
              ),
            ],
            if (!review.available) ...[
              const SizedBox(height: 7),
              const Text(
                'Legacy job: review the draft manually before approval.',
                style: TextStyle(
                  color: AshColors.smokeSilver,
                  fontSize: 12,
                ),
              ),
            ],
          ],
        ),
      ),
    );
  }
}

class _DraftField extends StatelessWidget {
  const _DraftField({
    required this.title,
    required this.controller,
    required this.editing,
    required this.maxLines,
  });

  final String title;
  final TextEditingController controller;
  final bool editing;
  final int maxLines;

  @override
  Widget build(BuildContext context) {
    return Card(
      margin: const EdgeInsets.only(bottom: 12),
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              title,
              style: const TextStyle(
                color: AshColors.mutedRose,
                fontWeight: FontWeight.w800,
              ),
            ),
            const SizedBox(height: 8),
            if (editing)
              TextField(
                controller: controller,
                minLines: 1,
                maxLines: maxLines,
              )
            else
              Text(
                controller.text.trim().isEmpty ? '—' : controller.text,
              ),
          ],
        ),
      ),
    );
  }
}

class _ProductResolverCard extends StatelessWidget {
  const _ProductResolverCard({
    required this.job,
    required this.controller,
    required this.busy,
    required this.onResolve,
  });

  final ContentJob job;
  final TextEditingController controller;
  final bool busy;
  final VoidCallback onResolve;

  @override
  Widget build(BuildContext context) {
    final rawGrounding = job.contentPackage['product_grounding'];
    final grounding = rawGrounding is Map ? rawGrounding : const {};
    final rawResolution = job.contentPackage['product_resolution'];
    final resolution = rawResolution is Map ? rawResolution : const {};
    final status = job.contentPackage['product_grounding_status']?.toString();
    final images = grounding['image_urls'];
    final imageCount = images is List ? images.length : 0;
    final canResolve = const {'BACKLOG', 'READY_FOR_REVIEW'}.contains(job.status);

    String text(dynamic value) => value?.toString().trim() ?? '';

    return Card(
      margin: const EdgeInsets.only(bottom: 12),
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text(
              'Product Resolver',
              style: TextStyle(
                color: AshColors.mutedRose,
                fontWeight: FontWeight.w900,
              ),
            ),
            const SizedBox(height: 8),
            if (status != null && status.isNotEmpty)
              Text('Grounding status: $status'),
            if (text(grounding['canonical_title']).isNotEmpty)
              Text('Title: ${text(grounding['canonical_title'])}'),
            if (text(grounding['shop_name']).isNotEmpty)
              Text('Shop: ${text(grounding['shop_name'])}'),
            if (text(grounding['price']).isNotEmpty)
              Text('Price: ${text(grounding['price'])}'),
            if (imageCount > 0) Text('Images: $imageCount'),
            if (text(resolution['provider']).isNotEmpty)
              Text('Provider: ${text(resolution['provider'])}'),
            if (text(resolution['resolved_url']).isNotEmpty)
              SelectableText('Resolved URL: ${text(resolution['resolved_url'])}'),
            if (grounding.isNotEmpty || resolution.isNotEmpty)
              const SizedBox(height: 10),
            TextField(
              controller: controller,
              enabled: canResolve && !busy,
              keyboardType: TextInputType.url,
              autocorrect: false,
              decoration: const InputDecoration(
                labelText: 'Shopee product URL',
                hintText: 'https://s.shopee.co.th/...',
                border: OutlineInputBorder(),
              ),
            ),
            if (canResolve) ...[
              const SizedBox(height: 10),
              FilledButton.icon(
                onPressed: busy ? null : onResolve,
                icon: const Icon(Icons.travel_explore_outlined),
                label: const Text('Resolve Product'),
              ),
              const SizedBox(height: 6),
              const Text(
                'This only resolves and stores product grounding. It does not approve, continue, or publish the job.',
                style: TextStyle(
                  color: AshColors.smokeSilver,
                  fontSize: 12,
                ),
              ),
            ],
          ],
        ),
      ),
    );
  }
}

class _ReadOnlySection extends StatelessWidget {
  const _ReadOnlySection({required this.title, required this.value});

  final String title;
  final String? value;

  @override
  Widget build(BuildContext context) {
    final text = value?.trim();
    return Card(
      margin: const EdgeInsets.only(bottom: 12),
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              title,
              style: const TextStyle(
                color: AshColors.mutedRose,
                fontWeight: FontWeight.w800,
              ),
            ),
            const SizedBox(height: 8),
            Text(text == null || text.isEmpty ? '—' : text),
          ],
        ),
      ),
    );
  }
}

class _Chip extends StatelessWidget {
  const _Chip({required this.label});
  final String label;

  @override
  Widget build(BuildContext context) {
    return Chip(
      label: Text(label),
      side: BorderSide(color: AshColors.indigoMist.withValues(alpha: 0.5)),
    );
  }
}
