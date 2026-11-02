enum ContentReadinessGroup {
  readyForExport,
  textOnly,
  needsRepair,
  pendingReconciliation,
  history,
  drafts,
}

class ContentSpecification {
  const ContentSpecification({this.constraints = const []});

  final List<String> constraints;

  Map<String, dynamic> toJson() => {
        'version': 1, 'platform': 'threads', 'channel_id': '@aiaize',
        'media_type': 'text', 'post_count': 5, 'sequence_type': 'connected',
        'content_constraints': constraints,
      };

  factory ContentSpecification.fromJson(Map<dynamic, dynamic> json) {
    final constraints = json['content_constraints'] ?? const <String>[];
    if (json['version'] != 1 || json['version'] is! int ||
        json['platform'] != 'threads' || json['channel_id'] != '@aiaize' ||
        json['media_type'] != 'text' || json['post_count'] != 5 ||
        json['post_count'] is! int || json['sequence_type'] != 'connected' ||
        constraints is! List || constraints.length > 10 ||
        constraints.any((item) => item is! String || item.trim().isEmpty || item.trim().runes.length > 500)) {
      throw const FormatException('Invalid text content settings');
    }
    return ContentSpecification(constraints: List.unmodifiable(constraints.cast<String>()));
  }
}

class ContentPost {
  const ContentPost({required this.position, required this.text});

  final int position;
  final String text;

  Map<String, dynamic> toJson() => {'position': position, 'text': text};

  static List<ContentPost> parseSequence(dynamic raw) {
    if (raw is! List || raw.length != 5) {
      throw const FormatException('Exactly five posts are required');
    }
    return List.unmodifiable(List.generate(5, (index) {
      final item = raw[index];
      if (item is! Map || item['position'] is! int || item['position'] != index + 1 ||
          item['text'] is! String || (item['text'] as String).trim().isEmpty ||
          (item['text'] as String).trim().runes.length > 500) {
        throw const FormatException('Five nonempty posts in order 1–5 are required');
      }
      return ContentPost(position: index + 1, text: item['text'] as String);
    }));
  }
}

class ContentJob {
  const ContentJob({
    required this.id,
    required this.idea,
    required this.status,
    required this.publishPlatform,
    required this.publishStatus,
    required this.contentPackage,
    this.score,
    this.scoreReason,
    this.hook,
    this.script,
    this.caption,
    this.cta,
    this.visualPrompt,
    this.motionPrompt,
    this.riskLevel,
    this.qaStatus,
    this.generatorProvider,
    this.generatorModel,
    this.publoraPostId,
    this.publishedAt,
    this.videoStoragePath,
    this.generatedAt,
    this.createdAt,
    this.updatedAt,
  });

  final String id;
  final String idea;
  final String status;
  final double? score;
  final String? scoreReason;
  final String? hook;
  final String? script;
  final String? caption;
  final String? cta;
  final String? visualPrompt;
  final String? motionPrompt;
  final String? riskLevel;
  final String? qaStatus;
  final String publishPlatform;
  final String publishStatus;
  final String? generatorProvider;
  final String? generatorModel;
  final String? publoraPostId;
  final DateTime? publishedAt;
  final String? videoStoragePath;
  final DateTime? generatedAt;
  final DateTime? createdAt;
  final DateTime? updatedAt;
  final Map<String, dynamic> contentPackage;

  bool get isTextSequence => contentPackage.containsKey('content_spec');
  ContentSpecification? get contentSpec {
    try {
      final raw = contentPackage['content_spec'];
      return raw is Map ? ContentSpecification.fromJson(raw) : null;
    } on FormatException {
      return null;
    }
  }
  int? get draftRevision {
    final value = contentPackage['draft_revision'];
    return value is int && value >= 0 ? value : null;
  }
  List<ContentPost> get posts {
    try {
      return ContentPost.parseSequence(contentPackage['posts']);
    } on FormatException {
      return const [];
    }
  }

  String get contentId =>
      contentPackage['content_id']?.toString().trim().isNotEmpty == true
          ? contentPackage['content_id'].toString()
          : id.substring(0, id.length < 8 ? id.length : 8).toUpperCase();

  String get format => contentPackage['format']?.toString() ?? 'content';
  String get goal => contentPackage['goal']?.toString() ?? '-';
  String get priority => contentPackage['priority']?.toString() ?? 'MEDIUM';
  bool get needsVideo => contentPackage['needs_video'] == true;
  String get pipelineRoute =>
      contentPackage['pipeline_route']?.toString() ?? '-';
  String get assetStatus =>
      contentPackage['asset_status']?.toString() ?? '-';
  String? get assetStoragePath =>
      contentPackage['asset_storage_path']?.toString();
  bool get hasCaption => caption?.trim().isNotEmpty ?? false;
  bool get requiresMedia =>
      needsVideo || pipelineRoute == 'VIDEO' || pipelineRoute == 'VISUAL';
  bool get hasReadyMediaMetadata =>
      assetStatus == 'READY' &&
      (pipelineRoute == 'VIDEO' || needsVideo
          ? (videoStoragePath?.trim().isNotEmpty ?? false)
          : (assetStoragePath?.trim().isNotEmpty ?? false));

  // This is metadata readiness only; a signed preview/download must still succeed.
  ContentReadinessGroup get readinessGroup {
    if (status == 'ARCHIVED' || status == 'PUBLISHED') {
      return ContentReadinessGroup.history;
    }
    if (status == 'PUBLISHING' || status == 'PUBLISH_FAILED') {
      return ContentReadinessGroup.pendingReconciliation;
    }
    if (status.endsWith('_FAILED')) {
      return ContentReadinessGroup.needsRepair;
    }
    if (status != 'READY_TO_PUBLISH') {
      return ContentReadinessGroup.drafts;
    }
    if (!hasCaption) {
      return ContentReadinessGroup.needsRepair;
    }
    if (pipelineRoute == 'TEXT' && !needsVideo) {
      return ContentReadinessGroup.textOnly;
    }
    if (requiresMedia && hasReadyMediaMetadata) {
      return ContentReadinessGroup.readyForExport;
    }
    return ContentReadinessGroup.needsRepair;
  }

  String get readinessReason {
    switch (readinessGroup) {
      case ContentReadinessGroup.readyForExport:
        return 'Media metadata ready; verify preview before export';
      case ContentReadinessGroup.textOnly:
        return 'Caption ready for manual copy';
      case ContentReadinessGroup.needsRepair:
        if (status.endsWith('_FAILED')) {
          return blocker ?? 'Generation failed';
        }
        if (!hasCaption) {
          return 'Caption missing';
        }
        if (!requiresMedia) {
          return 'Unknown media route; review required';
        }
        return 'Required media is not ready';
      case ContentReadinessGroup.pendingReconciliation:
        return 'Publishing outcome requires reconciliation; do not retry';
      case ContentReadinessGroup.history:
        return 'Historical job';
      case ContentReadinessGroup.drafts:
        return 'Draft or processing; not ready for export';
    }
  }

  DateTime? get scheduledTime =>
      _asDate(contentPackage['scheduled_time']);

  DateTime? get plannedDate {
    final value = contentPackage['planned_date']?.toString();
    if (value == null || value.isEmpty) return null;
    return DateTime.tryParse(value);
  }

  String? get blocker {
    final explicit = contentPackage['blocker']?.toString();
    if (explicit != null && explicit.trim().isNotEmpty) return explicit.trim();
    if (status == 'GENERATION_FAILED') return 'Generation failed';
    if (status == 'ASSET_FAILED') return 'Asset generation failed';
    if (status == 'AUDIO_FAILED') return 'Audio generation failed';
    if (status == 'RENDER_FAILED') return 'Render failed';
    if (status == 'PUBLISH_FAILED') return 'Publish failed';
    if (needsVideo && status == 'BACKLOG') return 'Waiting for video pipeline';
    return null;
  }

  factory ContentJob.fromJson(Map<String, dynamic> json) {
    final rawPackage = json['content_package'];
    return ContentJob(
      id: json['id']?.toString() ?? '',
      idea: json['idea']?.toString() ?? '',
      status: json['status']?.toString() ?? 'NEW',
      score: _asDouble(json['score']),
      scoreReason: json['score_reason']?.toString(),
      hook: json['hook']?.toString(),
      script: json['script']?.toString(),
      caption: json['caption']?.toString(),
      cta: json['cta']?.toString(),
      visualPrompt: json['visual_prompt']?.toString(),
      motionPrompt: json['motion_prompt']?.toString(),
      riskLevel: json['risk_level']?.toString(),
      qaStatus: json['qa_status']?.toString(),
      publishPlatform: json['publish_platform']?.toString() ?? '-',
      publishStatus: json['publish_status']?.toString() ?? 'PENDING',
      generatorProvider: json['generator_provider']?.toString(),
      generatorModel: json['generator_model']?.toString(),
      publoraPostId: json['publora_post_id']?.toString(),
      publishedAt: _asDate(json['published_at']),
      videoStoragePath: json['video_storage_path']?.toString(),
      generatedAt: _asDate(json['generated_at']),
      createdAt: _asDate(json['created_at']),
      updatedAt: _asDate(json['updated_at']),
      contentPackage: rawPackage is Map<String, dynamic>
          ? rawPackage
          : rawPackage is Map
              ? rawPackage.map((key, value) => MapEntry(key.toString(), value))
              : const <String, dynamic>{},
    );
  }

  static double? _asDouble(dynamic value) {
    if (value == null) return null;
    if (value is num) return value.toDouble();
    return double.tryParse(value.toString());
  }

  static DateTime? _asDate(dynamic value) {
    if (value == null) return null;
    return DateTime.tryParse(value.toString());
  }
}
