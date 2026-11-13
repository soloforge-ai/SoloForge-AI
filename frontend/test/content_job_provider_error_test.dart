import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:frontend/models/content_job.dart';
import 'package:frontend/pages/content_job_page.dart';
import 'package:frontend/services/content_job_service.dart';

class OfflineContentJobService extends ContentJobService {
  @override
  Future<ContentFeedback> getPerformanceFeedback(String id) async {
    throw Exception('Offline');
  }
}

void main() {
  test('shows sanitized Pollinations generation errors on failed jobs', () {
    final job = ContentJob.fromJson({
      'id': 'job',
      'idea': 'A selected idea',
      'status': 'GENERATION_FAILED',
      'error_message':
          'Pollinations: key authentication or model permission was rejected',
      'content_package': const <String, dynamic>{},
    });

    expect(
      job.blocker,
      'Pollinations: key authentication or model permission was rejected',
    );
  });

  test('does not expose arbitrary generation error details', () {
    final job = ContentJob.fromJson({
      'id': 'job',
      'idea': 'A selected idea',
      'status': 'GENERATION_FAILED',
      'error_message': 'Provider internals may contain private data',
      'content_package': const <String, dynamic>{},
    });

    expect(job.blocker, 'Generation failed');
  });

  testWidgets('shows the safe provider error on the failed job page', (
    tester,
  ) async {
    const message =
        'Pollinations: key authentication or model permission was rejected';
    final job = ContentJob.fromJson({
      'id': 'job',
      'idea': 'A selected idea',
      'status': 'GENERATION_FAILED',
      'error_message': message,
      'content_package': const <String, dynamic>{},
    });

    await tester.pumpWidget(
      MaterialApp(
        home: ContentJobPage(job: job, service: OfflineContentJobService()),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text(message), findsAtLeastNWidgets(1));
  });
}
