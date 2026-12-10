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

Future<void> openCard(WidgetTester tester, OfflineIntentService service) async {
  await tester.pumpWidget(MaterialApp(home: Scaffold(
    body: SingleChildScrollView(child: ProductionIntentCard(service: service)),
  )));
}

void main() {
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
