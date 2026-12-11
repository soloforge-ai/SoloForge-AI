import 'dart:convert';
import 'dart:typed_data';

import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:frontend/services/content_job_service.dart';
import 'package:frontend/widgets/production_intent_card.dart';

class OfflineIntentService extends ContentJobService {
  final requests = <({String action, Map<String, dynamic>? body})>[];

  @override
  Future<Map<String, dynamic>> intentAction(String action, {
    Map<String, dynamic>? body,
  }) async {
    requests.add((action: action, body: body));
    if (action == 'analyze') {
      return {'source': {'spoiler': 'unknown'}, 'options': [
        {'id': 'quote_card', 'title': 'Quote card',
         'reason': 'Keep the excerpt verbatim.',
         'availability': 'BLOCKED', 'reasons': ['UNSUPPORTED_OUTPUT']},
      ]};
    }
    return {'state': 'BLOCKED', 'reasons': ['PRICE_FREE_IMAGE_REQUIRED']};
  }
}

class OfflineBatchPicker extends FilePicker {
  OfflineBatchPicker(this.batches);
  final List<List<PlatformFile>> batches;

  @override
  Future<FilePickerResult?> pickFiles({String? dialogTitle, String? initialDirectory,
    FileType type = FileType.any, List<String>? allowedExtensions,
    Function(FilePickerStatus)? onFileLoading, bool allowCompression = true,
    int compressionQuality = 30, bool allowMultiple = false, bool withData = false,
    bool withReadStream = false, bool lockParentWindow = false,
    bool readSequential = false}) async {
    expect(allowMultiple && withData && readSequential, isTrue);
    return FilePickerResult(batches.removeAt(0));
  }
}

Future<void> openCard(WidgetTester tester, OfflineIntentService service, {FilePicker? filePicker}) async {
  await tester.pumpWidget(MaterialApp(home: Scaffold(
    body: SingleChildScrollView(child: ProductionIntentCard(service: service, filePicker: filePicker)),
  )));
}

void main() {
  testWidgets('mobile batch accepts two originals, keeps them on errors and supports removal', (tester) async {
    tester.view.physicalSize = const Size(390, 844);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    final png = base64Decode('iVBORw0KGgoAAAANSUhEUgAAACAAAAAgCAIAAAD8GO2jAAAALUlEQVR4nGNUi+lhoCVgoqnpoxaMWjBqwagFoxaMWjBqwagFoxaMWjBqARUBAFgwAU6ZORafAAAAAElFTkSuQmCC');
    PlatformFile photo(String name) => PlatformFile(name: name, size: png.length, bytes: png);
    final filePicker = OfflineBatchPicker([
      [photo('front.png'), photo('side.png'),
        PlatformFile(name: 'bad.png', size: 3, bytes: Uint8List.fromList([1, 2, 3]))],
      [photo('detail.png')],
    ]);
    final service = OfflineIntentService();
    await openCard(tester, service, filePicker: filePicker);
    tester.widget<DropdownButton<String>>(find.byType(DropdownButton<String>).first)
        .onChanged!('product');
    await tester.pumpAndSettle();
    final pick = find.widgetWithText(OutlinedButton, 'Attach product photos');
    Future<void> attach() async {
      await tester.ensureVisible(pick);
      await tester.runAsync(() async {
        tester.widget<OutlinedButton>(pick).onPressed!();
        await tester.pump();
        for (var i = 0; i < 100; i++) {
          await Future<void>.delayed(const Duration(milliseconds: 75));
          await tester.pump();
          if (tester.widget<OutlinedButton>(pick).onPressed != null) return;
        }
        fail('Attachment validation did not complete.');
      });
      await tester.pumpAndSettle();
    }
    expect(find.textContaining('0/4 attachments'), findsOneWidget);
    await attach();
    expect(find.textContaining('2/4 attachments'), findsOneWidget);
    expect(find.text('bad.png: use JPEG, PNG or WebP.'), findsOneWidget);
    expect(find.text('front.png'), findsOneWidget);
    final side = find.widgetWithText(InputChip, 'side.png');
    expect(side, findsOneWidget);
    tester.widget<InputChip>(side).onDeleted!();
    await tester.pumpAndSettle();
    await attach();
    expect(find.text('side.png'), findsNothing);
    expect(find.text('detail.png'), findsOneWidget);
    final analyze = find.widgetWithText(FilledButton, 'Suggest formats');
    await tester.ensureVisible(analyze);
    await tester.tap(analyze);
    await tester.pumpAndSettle();
    expect((service.requests.single.body!['attachments'] as List)
        .map((file) => file['name']), ['front.png', 'detail.png']);
    expect(tester.takeException(), isNull);
  });

  testWidgets('quote analysis preserves the excerpt and explains unavailable production', (tester) async {
    final service = OfflineIntentService();
    await openCard(tester, service);
    const excerpt = ' “คืนที่ไร้ดาว”\nบรรทัดสอง ';
    await tester.enterText(find.byType(TextField).first, excerpt);
    tester.widget<DropdownButton<String>>(find.byType(DropdownButton<String>).first)
        .onChanged!('quote');
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(FilledButton, 'Suggest formats'));
    await tester.pumpAndSettle();
    expect(service.requests.single.body!['text'], excerpt);
    expect(service.requests.single.body!['kind'], 'quote');
    expect(find.text('Spoiler status unknown'), findsOneWidget);
    expect(find.textContaining('Keep the excerpt verbatim.'), findsOneWidget);
    expect(find.textContaining('not available for local production'), findsOneWidget);
    expect(find.text('Use this format'), findsNothing);
  });

  testWidgets('direct one-image request skips suggestions and keeps no-price constraint', (tester) async {
    final service = OfflineIntentService();
    await openCard(tester, service);
    await tester.enterText(find.byType(TextField).first, 'Bottle, price 499');
    tester.widget<DropdownButton<String>>(find.byType(DropdownButton<String>).last)
        .onChanged!('review_image');
    await tester.pumpAndSettle();
    final noPrice = find.widgetWithText(CheckboxListTile, 'Exclude price from the output');
    await tester.ensureVisible(noPrice);
    await tester.tap(noPrice);
    await tester.pumpAndSettle();
    final submit = find.widgetWithText(FilledButton, 'Produce requested output');
    await tester.ensureVisible(submit);
    await tester.tap(submit);
    await tester.pumpAndSettle();
    expect(service.requests.single.action, 'produce');
    expect(service.requests.single.body!['command'], {
      'output': 'review_image', 'quantity': 1, 'no_price': true,
    });
    expect(find.text('Confirm that the original image shows no price.'), findsOneWidget);
  });
}
