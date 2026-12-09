import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:frontend/pages/content_job_page.dart' show kProductPromoEnabled;
import 'package:frontend/services/content_job_service.dart';
import 'package:frontend/widgets/product_promo_card.dart';
import 'package:video_player_platform_interface/video_player_platform_interface.dart';

final png = base64Decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=');
final outputHash = List.filled(64, 'a').join();
final sourceHash = List.filled(64, 'b').join();
final snapshotHash = List.filled(64, 'c').join();

Map<String, dynamic> job({String state = 'READY', bool approved = false}) => {
  'id': 'job', 'content_package': {'local_promo': {
    'state': state, 'output_sha256': outputHash, 'snapshot_sha256': snapshotHash,
    'brief': {'canonical_title': 'Bottle', 'hook': 'Daily bottle', 'claims': ['500 ml'],
      'facts': [{'text': '500 ml', 'evidence': 'Owner checked label'}],
      'cta': 'See details', 'revision': 1, 'source_sha256': sourceHash},
    'storyboard': {'scenes': [
      {'start': 0, 'end': 3, 'role': 'HOOK', 'text': 'Daily bottle'},
      {'start': 3, 'end': 11, 'role': 'PRODUCT', 'text': '500 ml'},
      {'start': 11, 'end': 15, 'role': 'CTA', 'text': 'See details'},
    ]},
    'storyboard_approval': {'approved': true},
    'final_review': {'approved': approved},
  }},
};

class OfflinePromoService extends ContentJobService {
  Map<String, dynamic> current = job();
  final requests = <Map<String, dynamic>>[];
  final exports = <Uint8List>[];
  String? failure;
  @override
  Future<Map<String, dynamic>> promoAction(String suffix, {
    String method = 'GET', Map<String, dynamic>? body,
  }) async {
    requests.add({'path': suffix, 'method': method, 'body': body});
    if (failure == 'action') throw Exception('Session expired');
    if (suffix == 'local-promo/jobs') return {'items': []};
    if (suffix.endsWith('/review')) {
      (current['content_package']['local_promo'] as Map)['final_review'] = {
        'approved': body!['approved'],
      };
    }
    return Map<String, dynamic>.from(jsonDecode(jsonEncode(current)) as Map);
  }
  @override
  Future<Uint8List> promoVideo(String jobId, String expectedHash, {
    bool export = false, bool original = false,
  }) async {
    expect(jobId, 'job');
    expect(expectedHash, original ? sourceHash : outputHash);
    if (original) return png;
    if (failure == 'video') throw const FormatException('Video changed');
    if (export && failure == 'export') throw Exception('Approve current artifact');
    final bytes = Uint8List.fromList([1, 2, 3, 4]);
    if (export) exports.add(bytes);
    return bytes;
  }
}

class OfflineVideo extends VideoPlayerPlatform {
  bool fail = false;
  final events = <int, StreamController<VideoEvent>>{};
  final disposals = <int, Completer<void>>{};
  final calls = <String>[];
  @override
  Future<void> init() async {}
  @override
  Future<int?> create(DataSource source) async {
    expect(source.sourceType, DataSourceType.file);
    final id = events.length;
    final stream = StreamController<VideoEvent>();
    events[id] = stream;
    disposals[id] = Completer<void>();
    if (fail) {
      stream.addError(PlatformException(code: 'offline', message: 'Decoder unavailable'));
    } else {
      stream.add(VideoEvent(eventType: VideoEventType.initialized,
          duration: const Duration(seconds: 15), size: const Size(1080, 1920)));
    }
    return id;
  }
  @override
  Future<int?> createWithOptions(VideoCreationOptions options) => create(options.dataSource);
  @override
  Stream<VideoEvent> videoEventsFor(int id) => events[id]!.stream;
  @override
  Future<void> dispose(int id) async {
    calls.add('dispose');
    await events[id]!.close();
    disposals[id]!.complete();
  }
  @override
  Future<void> play(int id) async { calls.add('play'); }
  @override
  Future<void> pause(int id) async { calls.add('pause'); }
  @override
  Future<void> setLooping(int id, bool value) async {}
  @override
  Future<void> setVolume(int id, double value) async {}
  @override
  Future<void> setPlaybackSpeed(int id, double value) async {}
  @override
  Future<void> setMixWithOthers(bool value) async {}
  @override
  Future<void> seekTo(int id, Duration position) async {}
  @override
  Future<Duration> getPosition(int id) async => Duration.zero;
  @override
  Widget buildView(int id) => const SizedBox(key: Key('offline-video-view'));
}

class OfflinePicker extends FilePicker {
  Uint8List? saved;
  bool cancel = false;
  @override
  Future<FilePickerResult?> pickFiles({String? dialogTitle, String? initialDirectory,
    FileType type = FileType.any, List<String>? allowedExtensions,
    Function(FilePickerStatus)? onFileLoading, bool allowCompression = true,
    int compressionQuality = 30, bool allowMultiple = false, bool withData = false,
    bool withReadStream = false, bool lockParentWindow = false,
    bool readSequential = false}) async => cancel ? null : FilePickerResult([
      PlatformFile(name: 'product.png', size: png.length, bytes: png),
    ]);
  @override
  Future<String?> saveFile({String? dialogTitle, String? fileName,
    String? initialDirectory, FileType type = FileType.any,
    List<String>? allowedExtensions, Uint8List? bytes, bool lockParentWindow = false}) async {
    expect(fileName, 'product-promo.mp4');
    expect(allowedExtensions, ['mp4']);
    saved = bytes;
    return null; // User cancellation is a normal result.
  }
}

void main() {
  test('Product Promo UI is disabled without explicit compile-time opt-in', () {
    expect(kProductPromoEnabled, isFalse);
  });
  TestWidgetsFlutterBinding.ensureInitialized();
  late Directory directory;
  late OfflineVideo video;
  late OfflinePicker picker;
  late OfflinePromoService service;
  var shares = 0;
  final messenger = TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;

  setUp(() async {
    directory = await Directory.systemTemp.createTemp('promo-widget-test-');
    video = OfflineVideo(); VideoPlayerPlatform.instance = video;
    picker = OfflinePicker(); FilePicker.platform = picker;
    service = OfflinePromoService(); shares = 0;
    messenger.setMockMethodCallHandler(const MethodChannel('plugins.flutter.io/path_provider'),
        (_) async {
          // Exercise completion-based waiting, including a slow CI filesystem.
          await Future<void>.delayed(const Duration(milliseconds: 150));
          return directory.path;
        });
    messenger.setMockMethodCallHandler(const MethodChannel('dev.fluttercommunity.plus/share'),
        (call) async { shares++; return 'offline.target'; });
  });
  tearDown(() async {
    messenger.setMockMethodCallHandler(const MethodChannel('plugins.flutter.io/path_provider'), null);
    messenger.setMockMethodCallHandler(const MethodChannel('dev.fluttercommunity.plus/share'), null);
    if (await directory.exists()) await directory.delete(recursive: true);
  });

  Future<void> mount(WidgetTester tester, {String? id = 'job'}) async {
    await tester.pumpWidget(MaterialApp(home: Scaffold(body: SingleChildScrollView(
      child: ProductPromoCard(service: service, jobId: id),
    ))));
    await tester.pumpAndSettle();
  }
  bool enabled(WidgetTester tester, String label) =>
      tester.widget<OutlinedButton>(find.widgetWithText(OutlinedButton, label)).onPressed != null;
  Future<void> tap(WidgetTester tester, String label) async {
    final finder = find.widgetWithText(OutlinedButton, label);
    await tester.ensureVisible(finder);
    // Start the action outside FakeAsync: preview and sharing await real file I/O.
    await tester.runAsync(() async {
      await tester.tap(finder);
    });
    for (var attempt = 0; attempt < 100; attempt++) {
      await tester.pump(const Duration(milliseconds: 50));
      // VideoProgressIndicator also contains a LinearProgressIndicator after
      // successful playback. Form fields reflect _busy without changing labels.
      if (tester.widget<TextField>(find.byType(TextField).first).enabled == true) return;
      await tester.runAsync(() async => Future<void>.delayed(const Duration(milliseconds: 50)));
    }
    fail('Product Promo action did not complete: $label; video calls: ${video.calls}; created: ${video.events.keys}');
  }
  Future<void> close(WidgetTester tester) async {
    await tester.runAsync(() async {
      await tester.pumpWidget(const SizedBox());
      await Future.wait(video.disposals.values.map((c) => c.future))
          .timeout(const Duration(seconds: 5));
      // Widget disposal also deletes the preview directory after player disposal.
      for (var attempt = 0; attempt < 100; attempt++) {
        if (await directory.list().where((entry) => entry.path
            .split(Platform.pathSeparator).last.startsWith('soloforge-promo-')).isEmpty) {
          return;
        }
        await Future<void>.delayed(const Duration(milliseconds: 50));
      }
      fail('Preview files were not cleaned up after disposal');
    });
  }

  testWidgets('refreshing a pending render opens review without starting another render', (tester) async {
    service.current = job(state: 'RENDERING');
    await mount(tester);
    expect(find.text('Revision 1 · RENDERING'), findsOneWidget);
    expect(find.text('Play current MP4 preview'), findsNothing);

    service.current = job();
    await tap(tester, 'Refresh render status');
    expect(find.text('Revision 1 · READY'), findsOneWidget);
    expect(enabled(tester, 'Play current MP4 preview'), isTrue);
    expect(enabled(tester, 'Save MP4'), isFalse);
    expect(service.requests.last, {
      'path': 'job/local-promo', 'method': 'GET', 'body': null,
    });
    expect(service.requests.every((request) => request['method'] == 'GET'), isTrue);
    await close(tester);
  });

  testWidgets('preview then explicit hash-bound approval enables save/share; reject disables export', (tester) async {
    await mount(tester);
    expect(enabled(tester, 'Approve final video'), isFalse);
    expect(enabled(tester, 'Save MP4'), isFalse);
    await tap(tester, 'Play current MP4 preview');
    expect(video.calls, contains('play'));
    expect(find.byKey(const Key('offline-video-view')), findsOneWidget);
    await tap(tester, 'Approve final video');
    expect(service.requests.last['body'], {'revision': 1, 'sha256': outputHash, 'approved': true});
    await tap(tester, 'Save MP4');
    expect(picker.saved, orderedEquals([1, 2, 3, 4]));
    await tap(tester, 'Share MP4');
    expect(shares, 1); expect(service.exports.length, 2);
    await tap(tester, 'Reject final video');
    expect(service.requests.last['body']['approved'], isFalse);
    expect(enabled(tester, 'Save MP4'), isFalse);
    await close(tester);
    expect(video.calls, contains('dispose'));
  });

  for (final failure in ['decoder', 'video']) {
    testWidgets('$failure failure cannot authorize final review', (tester) async {
      video.fail = failure == 'decoder'; service.failure = failure == 'video' ? 'video' : null;
      await mount(tester);
      await tap(tester, 'Play current MP4 preview');
      expect(enabled(tester, 'Approve final video'), isFalse);
      expect(enabled(tester, 'Share MP4'), isFalse);
      expect(find.textContaining(failure == 'decoder' ? 'Decoder unavailable' : 'Video changed'), findsOneWidget);
      await close(tester);
    });
  }

  testWidgets('dirty copy disables approval/render/export until a new revision is saved', (tester) async {
    service.current = job(approved: true);
    await mount(tester);
    await tester.enterText(find.byType(TextField).at(1), 'Changed hook');
    await tester.pump();
    for (final label in ['Approve saved storyboard and claims', 'Render locally', 'Save MP4', 'Share MP4']) {
      expect(enabled(tester, label), isFalse);
    }
    await tap(tester, 'Save new revision (clears approvals)');
    expect(service.requests.last['method'], 'PUT');
    expect(service.requests.last['body']['expected_revision'], 1);
    expect(service.requests.last['body']['hook'], 'Changed hook');
    await close(tester);
  });

  testWidgets('create requires original image; picker cancellation does not create a job', (tester) async {
    await mount(tester, id: null);
    picker.cancel = true;
    await tap(tester, 'Choose original image');
    await tap(tester, 'Create storyboard');
    expect(find.textContaining('Select the original product image'), findsOneWidget);
    expect(service.requests.where((r) => r['method'] == 'POST'), isEmpty);
    picker.cancel = false;
    await tap(tester, 'Choose original image');
    for (var i = 0; i < 5; i++) {
      await tester.enterText(find.byType(TextField).at(i), ['Bottle', 'Hook', '500 ml', 'Label checked', 'CTA'][i]);
    }
    await tap(tester, 'Create storyboard');
    expect(service.requests.last['path'], 'local-promo');
    expect(service.requests.last['body']['image_base64'], base64Encode(png));
    expect(service.requests.last['body']['expected_revision'], 0);
    await close(tester);
  });

  testWidgets('expired session reports error without playback or export', (tester) async {
    service.failure = 'action';
    await mount(tester);
    expect(find.textContaining('Session expired'), findsOneWidget);
    expect(video.calls, isEmpty); expect(service.exports, isEmpty);
    await close(tester);
  });

  testWidgets('server export rejection never reaches a native destination', (tester) async {
    service.current = job(approved: true); service.failure = 'export';
    await mount(tester);
    await tap(tester, 'Share MP4');
    expect(shares, 0); expect(service.exports, isEmpty);
    expect(find.textContaining('Approve current artifact'), findsOneWidget);
    await close(tester);
  });
}
