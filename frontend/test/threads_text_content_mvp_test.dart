import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:frontend/models/content_job.dart';
import 'package:frontend/pages/content_job_page.dart';
import 'package:frontend/pages/home_page.dart';
import 'package:frontend/services/content_job_service.dart';
import 'package:frontend/services/pollinations_session_service.dart';
import 'package:frontend/services/soloforge_session_service.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

const spec = ContentSpecification(constraints: ['Do not invent personal experience']);
const idea = 'Telegram Bot automation';
final fixturePosts = [
  const ContentPost(position: 1, text: 'Start Telegram Bot automation with one repeated task.'),
  const ContentPost(position: 2, text: 'For that task, write down its inputs and expected result.'),
  const ContentPost(position: 3, text: 'Next connect those inputs to a test bot with fake data.'),
  const ContentPost(position: 4, text: 'Review that result and repair errors before trusting it.'),
  const ContentPost(position: 5, text: 'Start with that verified task, then choose what comes next.'),
];

ContentJob draft({int revision = 1, List<ContentPost>? posts, String status = 'READY_FOR_REVIEW'}) =>
    ContentJob.fromJson({
      'id': 'offline-job', 'idea': idea, 'status': status,
      'publish_platform': 'threads', 'publish_status': 'PENDING',
      'content_package': {
        'content_spec': spec.toJson(), 'draft_revision': revision,
        'posts': (posts ?? fixturePosts).map((post) => post.toJson()).toList(),
        'needs_video': false, 'format': 'text_sequence',
      },
    });

class OfflineSession extends SoloForgeSessionService {
  @override
  Future<Map<String, String>> authorizationHeaders() async => {'Authorization': 'Bearer test-only-owner'};
}

class OfflinePollinations extends PollinationsSessionService {
  @override
  Future<void> startListening({required Future<void> Function(Uri uri) onCallback}) async {}
  @override
  Future<PollinationsSessionState> status() async => const PollinationsSessionState(connected: false);
  @override
  Future<PollinationsSessionState> handleWebCallbackIfPresent() => status();
}

// The only fake generator and draft store are in this test file.
class MemoryContentService extends ContentJobService {
  ContentJob current = draft();
  bool created = false;
  bool failSave = false;
  bool failReload = false;
  int forbiddenEffects = 0;
  ContentSpecification? selected;

  @override
  Future<IdeaAnalysis> analyzeIdea(String value, {ContentSpecification? contentSpec}) async {
    selected = contentSpec;
    return IdeaAnalysis.fromJson({
      'idea': value, 'recommended_format': 'text_sequence',
      'miniboss': {'score': 70, 'decision': 'BACKLOG'},
      'options': [{
        'id': 'text_sequence', 'title': '5 Connected Threads Posts', 'rank': 1,
        'fit_score': 100, 'recommended': true, 'platforms': ['threads'],
        'goal': 'education', 'needs_video': false,
      }],
    });
  }

  @override
  Future<ContentJob> createFromIdea({required String idea, String? recommendationId,
    ContentSpecification? contentSpec, required bool generateNow}) async {
    expect(generateNow, isTrue);
    expect(contentSpec?.toJson(), spec.toJson());
    selected = contentSpec;
    created = true;
    return current; // Deterministic connected-sequence fixture; never a provider.
  }

  @override
  Future<List<ContentJob>> getJobs({int limit = 100}) async => created ? [current] : [];
  @override
  Future<ContentJob> getJob(String id) async {
    if (failReload) throw Exception('Offline reload failure');
    return current;
  }
  @override
  Future<ContentJob> updateSequenceDraft(String id, {
    required List<ContentPost> posts, required int expectedRevision,
  }) async {
    if (failSave) throw Exception('Offline save failure');
    if (expectedRevision != current.draftRevision) throw Exception('Draft changed elsewhere. Your edits are kept.');
    ContentPost.parseSequence(posts.map((post) => post.toJson()).toList());
    current = draft(revision: expectedRevision + 1, posts: posts, status: current.status);
    return current;
  }

  Never forbidden() { forbiddenEffects++; throw TestFailure('Unexpected media/pipeline execution'); }
  @override
  Future<ContentFeedback> getPerformanceFeedback(String id) async => forbidden();
  @override
  Future<ContentAssetPreview> getAssetPreview(String id) async => forbidden();
  @override
  Future<ContentJob> approve(String id) async => forbidden();
  @override
  Future<ContentJob> continuePipeline(String id) async => forbidden();
  @override
  Future<ContentJob> regenerate(String id) async => forbidden();
}

class DenyNetwork extends HttpOverrides {
  @override
  HttpClient createHttpClient(SecurityContext? context) => throw TestFailure('Unexpected network call');
}

Future<void> reveal(WidgetTester tester, Finder finder) async {
  final scrollable = find.descendant(of: find.byType(ListView).last,
    matching: find.byType(Scrollable)).first;
  tester.state<ScrollableState>(scrollable).position.jumpTo(0);
  await tester.pump();
  await tester.scrollUntilVisible(finder, 180, scrollable: scrollable);
  await tester.pumpAndSettle();
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  HttpOverrides? previousHttp;
  setUp(() {
    previousHttp = HttpOverrides.current;
    HttpOverrides.global = DenyNetwork();
  });
  tearDown(() { HttpOverrides.global = previousHttp; });

  test('typed sequence rejects invalid count, order, types and empty text', () {
    final raw = fixturePosts.map((post) => post.toJson()).toList();
    expect(ContentPost.parseSequence(raw).length, 5);
    for (final invalid in [raw.take(4).toList(), [...raw, raw.first], raw.reversed.toList(),
      raw.map((post) => {...post, 'text': ' '}).toList(),
      raw.map((post) => {...post, 'position': '1'}).toList()]) {
      expect(() => ContentPost.parseSequence(invalid), throwsFormatException);
    }
    expect(() => ContentSpecification.fromJson({...spec.toJson(), 'platform': 'tiktok'}), throwsFormatException);
    expect(draft().draftRevision, 1);
    final legacy = ContentJob.fromJson({'id': 'legacy', 'caption': 'caption'});
    expect(legacy.isTextSequence, isFalse);
    expect(legacy.caption, 'caption');
  });

  test('HTTP service round trip sends spec, posts and expected revision only', () async {
    var stored = draft();
    final service = ContentJobService(sessionService: OfflineSession(), client: MockClient((request) async {
      if (request.method == 'POST') {
        final body = jsonDecode(request.body) as Map;
        expect(body['content_spec'], spec.toJson());
        expect(request.headers['Authorization'], 'Bearer test-only-owner');
      } else if (request.method == 'PATCH') {
        final body = jsonDecode(request.body) as Map;
        expect(body.keys.toSet(), {'posts', 'expected_revision'});
        expect(body['expected_revision'], 1);
        stored = draft(revision: 2, posts: ContentPost.parseSequence(body['posts']));
      } else {
        expect(request.method, 'GET');
      }
      return http.Response(jsonEncode({
        'id': stored.id, 'idea': stored.idea, 'status': stored.status,
        'content_package': stored.contentPackage,
      }), 200);
    }));
    await service.createFromIdea(idea: idea, contentSpec: spec, generateNow: false);
    final changed = [...fixturePosts];
    changed[1] = const ContentPost(position: 2, text: 'Edited task inputs');
    await service.updateSequenceDraft('offline-job', posts: changed, expectedRevision: 1);
    final reopened = await service.getJob('offline-job');
    expect(reopened.posts[1].text, 'Edited task inputs');
    expect(reopened.draftRevision, 2);
  });

  test('HTTP conflict reports recovery and invalid sequence never dispatches', () async {
    var calls = 0;
    final service = ContentJobService(sessionService: OfflineSession(), client: MockClient((request) async {
      calls++;
      return http.Response('{}', 409);
    }));
    await expectLater(service.updateSequenceDraft('offline-job', posts: fixturePosts, expectedRevision: 1),
      throwsA(predicate((error) => error.toString().contains('Your edits are kept'))));
    await expectLater(service.updateSequenceDraft('offline-job', posts: fixturePosts.take(4).toList(), expectedRevision: 1),
      throwsFormatException);
    expect(calls, 1);
  });

  testWidgets('composer → fake generation → edit/copy → save → queue/reopen/edit', (tester) async {
    final service = MemoryContentService();
    await tester.pumpWidget(MaterialApp(home: HomePage(contentJobService: service,
      pollinationsSessionService: OfflinePollinations())));
    await tester.pumpAndSettle();
    await reveal(tester, find.byKey(const Key('content-idea')));
    await tester.enterText(find.byKey(const Key('content-idea')), idea);
    await reveal(tester, find.byKey(const Key('content-constraints')));
    await tester.enterText(find.byKey(const Key('content-constraints')), spec.constraints.single);
    await reveal(tester, find.text('Analyze Idea'));
    await tester.tap(find.text('Analyze Idea'));
    await tester.pumpAndSettle();
    expect(service.selected?.toJson(), spec.toJson());
    await reveal(tester, find.text('Generate this'));
    await tester.tap(find.text('Generate this'));
    await tester.pumpAndSettle();
    expect(find.text('Threads draft'), findsOneWidget);
    await tester.enterText(find.byKey(const Key('post-editor-1')), 'Edited opening');
    String? clipboard;
    tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform, (call) async {
      if (call.method == 'Clipboard.setData') clipboard = (call.arguments as Map)['text'] as String;
      return null;
    });
    addTearDown(() => tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform, null));
    await tester.tap(find.byKey(const Key('copy-post-1')));
    await tester.pumpAndSettle();
    expect(clipboard, 'Edited opening');
    expect(service.current.posts[1].text, fixturePosts[1].text);
    await reveal(tester, find.byKey(const Key('save-sequence')));
    await tester.tap(find.byKey(const Key('save-sequence')));
    await tester.pumpAndSettle();
    expect(service.current.draftRevision, 2);
    expect(service.current.posts[0].text, 'Edited opening');
    await tester.pageBack();
    await tester.pumpAndSettle();
    await reveal(tester, find.text(idea));
    await tester.tap(find.text(idea));
    await tester.pumpAndSettle();
    expect(tester.widget<TextField>(find.byKey(const Key('post-editor-1'))).controller!.text, 'Edited opening');
    await tester.enterText(find.byKey(const Key('post-editor-1')), 'Edited after reopening');
    await reveal(tester, find.byKey(const Key('save-sequence')));
    await tester.tap(find.byKey(const Key('save-sequence')));
    await tester.pumpAndSettle();
    expect(service.current.draftRevision, 3);
    expect(service.forbiddenEffects, 0);
    expect(find.text('Approve'), findsNothing);
    expect(find.text('Continue Pipeline'), findsNothing);
  });

  testWidgets('conflict/failure keeps local edits and reload requires explicit discard', (tester) async {
    final service = MemoryContentService();
    await tester.pumpWidget(MaterialApp(home: ContentJobPage(job: service.current, service: service)));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('post-editor-1')), 'Unsaved local opening');
    service.current = draft(revision: 2);
    await reveal(tester, find.byKey(const Key('save-sequence')));
    await tester.tap(find.byKey(const Key('save-sequence')));
    await tester.pumpAndSettle();
    await reveal(tester, find.byKey(const Key('post-editor-1')));
    expect(tester.widget<TextField>(find.byKey(const Key('post-editor-1'))).controller!.text, 'Unsaved local opening');
    await tester.tap(find.byKey(const Key('reload-sequence')));
    await tester.pumpAndSettle();
    expect(find.text('Discard unsaved edits?'), findsOneWidget);
    await tester.tap(find.text('Keep editing'));
    await tester.pumpAndSettle();
    expect(tester.widget<TextField>(find.byKey(const Key('post-editor-1'))).controller!.text, 'Unsaved local opening');
    await tester.tap(find.byKey(const Key('reload-sequence')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Discard'));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('post-editor-1')), 'Newer local edit');
    service.failSave = true;
    await reveal(tester, find.byKey(const Key('save-sequence')));
    await tester.tap(find.byKey(const Key('save-sequence')));
    await tester.pumpAndSettle();
    await reveal(tester, find.byKey(const Key('post-editor-1')));
    expect(tester.widget<TextField>(find.byKey(const Key('post-editor-1'))).controller!.text, 'Newer local edit');
    expect(service.current.draftRevision, 2);
    expect(service.forbiddenEffects, 0);
  });

  testWidgets('all five posts have independent editors and clipboard controls', (tester) async {
    final service = MemoryContentService();
    await tester.pumpWidget(MaterialApp(home: ContentJobPage(job: service.current, service: service)));
    await tester.pumpAndSettle();
    String? clipboard;
    tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform, (call) async {
      if (call.method == 'Clipboard.setData') clipboard = (call.arguments as Map)['text'] as String;
      return null;
    });
    addTearDown(() => tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform, null));
    for (var position = 1; position <= 5; position++) {
      final editor = find.byKey(Key('post-editor-$position'));
      await reveal(tester, editor);
      await tester.enterText(editor, 'Edited post $position');
      final copy = find.byKey(Key('copy-post-$position'));
      await reveal(tester, copy);
      await tester.tap(copy);
      await tester.pumpAndSettle();
      expect(clipboard, 'Edited post $position');
    }
    await reveal(tester, find.byKey(const Key('save-sequence')));
    await tester.tap(find.byKey(const Key('save-sequence')));
    await tester.pumpAndSettle();
    expect(service.current.posts.map((post) => post.text).toList(),
      List.generate(5, (index) => 'Edited post ${index + 1}'));
    expect(service.forbiddenEffects, 0);
  });

  testWidgets('mobile text scaling, failed-generation draft and empty-post validation', (tester) async {
    tester.view.physicalSize = const Size(390, 844);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    final service = MemoryContentService()..current = draft(status: 'GENERATION_FAILED');
    await tester.pumpWidget(MaterialApp(builder: (context, child) => MediaQuery(
      data: MediaQuery.of(context).copyWith(textScaler: const TextScaler.linear(1.5)), child: child!),
      home: ContentJobPage(job: service.current, service: service)));
    await tester.pumpAndSettle();
    expect(tester.takeException(), isNull);
    await tester.enterText(find.byKey(const Key('post-editor-1')), ' ');
    await reveal(tester, find.byKey(const Key('save-sequence')));
    await tester.tap(find.byKey(const Key('save-sequence')));
    await tester.pumpAndSettle();
    expect(service.current.draftRevision, 1);
    expect(service.current.posts[0].text, fixturePosts[0].text);
    expect(tester.takeException(), isNull);
  });
}
