@TestOn('browser')
library;

import 'dart:async';
import 'dart:convert';
import 'dart:js_interop';
import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:frontend/models/content_job.dart';
import 'package:frontend/pages/home_page.dart';
import 'package:frontend/services/content_job_service.dart';
import 'package:frontend/services/promo_preview.dart';
import 'package:frontend/widgets/product_promo_card.dart';
import 'package:test_api/scaffolding.dart' show TestOn;
import 'package:web/web.dart' as web;

class _EmptyJobs extends ContentJobService {
  final promoRequests = <String>[];

  @override
  Future<List<ContentJob>> getJobs({int limit = 100}) async => [];

  @override
  Future<Map<String, dynamic>> promoAction(String suffix, {
    String method = 'GET', Map<String, dynamic>? body,
  }) async {
    promoRequests.add('$method $suffix');
    return {'items': []};
  }
}

void main() {
  testWidgets('an empty Content Queue can start a Product Promo', (tester) async {
    final service = _EmptyJobs();
    await tester.pumpWidget(MaterialApp(home: HomePage(contentJobService: service)));
    await tester.pump();
    await tester.tap(find.text('Product Promo'));
    await tester.pumpAndSettle();
    expect(find.byType(ProductPromoPage), findsOneWidget);
    expect(find.text('Create storyboard'), findsOneWidget);
    expect(service.promoRequests, ['GET local-promo/jobs']);
  });

  test('web preview opens a decodable MP4 from the exact verified bytes', () async {
    // A one-second synthetic H.264 clip, generated with FFmpeg.
    final bytes = base64Decode(
      'AAAAIGZ0eXBpc29tAAACAGlzb21pc28yYXZjMW1wNDEAAAMxbW9vdgAAAGxtdmhkAAAAAAAAAAAAAAAAAAAD6AAA'
      'A+gAAQAAAQAAAAAAAAAAAAAAAAEAAAAAAAAAAAAAAAAAAAABAAAAAAAAAAAAAAAAAABAAAAAAAAAAAAAAAAAAAAA'
      'AAAAAAAAAAAAAAAAAAAAAgAAAlx0cmFrAAAAXHRraGQAAAADAAAAAAAAAAAAAAABAAAAAAAAA+gAAAAAAAAAAAAA'
      'AAAAAAAAAAEAAAAAAAAAAAAAAAAAAAABAAAAAAAAAAAAAAAAAABAAAAAACAAAAAgAAAAAAAkZWR0cwAAABxlbHN0'
      'AAAAAAAAAAEAAAPoAAAAAAABAAAAAAHUbWRpYQAAACBtZGhkAAAAAAAAAAAAAAAAAABAAAAAQABVxAAAAAAALWhk'
      'bHIAAAAAAAAAAHZpZGUAAAAAAAAAAAAAAABWaWRlb0hhbmRsZXIAAAABf21pbmYAAAAUdm1oZAAAAAEAAAAAAAAA'
      'AAAAACRkaW5mAAAAHGRyZWYAAAAAAAAAAQAAAAx1cmwgAAAAAQAAAT9zdGJsAAAAv3N0c2QAAAAAAAAAAQAAAK9h'
      'dmMxAAAAAAAAAAEAAAAAAAAAAAAAAAAAAAAAACAAIABIAAAASAAAAAAAAAABFUxhdmM2MS4xOS4xMDEgbGlieDI2'
      'NAAAAAAAAAAAAAAAGP//AAAANWF2Y0MBZAAK/+EAGGdkAAqs2UlsBEAAAAMAQAAAAwEDxIllgAEABmjr48siwP34'
      '+AAAAAAQcGFzcAAAAAEAAAABAAAAFGJ0cnQAAAAAAAAW6AAAAAAAAAAYc3R0cwAAAAAAAAABAAAAAgAAIAAAAAAU'
      'c3RzcwAAAAAAAAABAAAAAQAAABxzdHNjAAAAAAAAAAEAAAABAAAAAgAAAAEAAAAcc3RzegAAAAAAAAAAAAAAAgAA'
      'AtAAAAANAAAAFHN0Y28AAAAAAAAAAQAAA2EAAABhdWR0YQAAAFltZXRhAAAAAAAAACFoZGxyAAAAAAAAAABtZGly'
      'YXBwbAAAAAAAAAAAAAAAACxpbHN0AAAAJKl0b28AAAAcZGF0YQAAAAEAAAAATGF2ZjYxLjcuMTAzAAAACGZyZWUA'
      'AALlbWRhdAAAAq0GBf//qdxF6b3m2Ui3lizYINkj7u94MjY0IC0gY29yZSAxNjQgcjMxMDggMzFlMTlmOSAtIEgu'
      'MjY0L01QRUctNCBBVkMgY29kZWMgLSBDb3B5bGVmdCAyMDAzLTIwMjMgLSBodHRwOi8vd3d3LnZpZGVvbGFuLm9y'
      'Zy94MjY0Lmh0bWwgLSBvcHRpb25zOiBjYWJhYz0xIHJlZj0zIGRlYmxvY2s9MTowOjAgYW5hbHlzZT0weDM6MHgx'
      'MTMgbWU9aGV4IHN1Ym1lPTcgcHN5PTEgcHN5X3JkPTEuMDA6MC4wMCBtaXhlZF9yZWY9MSBtZV9yYW5nZT0xNiBj'
      'aHJvbWFfbWU9MSB0cmVsbGlzPTEgOHg4ZGN0PTEgY3FtPTAgZGVhZHpvbmU9MjEsMTEgZmFzdF9wc2tpcD0xIGNo'
      'cm9tYV9xcF9vZmZzZXQ9LTIgdGhyZWFkcz0xIGxvb2thaGVhZF90aHJlYWRzPTEgc2xpY2VkX3RocmVhZHM9MCBu'
      'cj0wIGRlY2ltYXRlPTEgaW50ZXJsYWNlZD0wIGJsdXJheV9jb21wYXQ9MCBjb25zdHJhaW5lZF9pbnRyYT0wIGJm'
      'cmFtZXM9MyBiX3B5cmFtaWQ9MiBiX2FkYXB0PTEgYl9iaWFzPTAgZGlyZWN0PTEgd2VpZ2h0Yj0xIG9wZW5fZ29w'
      'PTAgd2VpZ2h0cD0yIGtleWludD0yNTAga2V5aW50X21pbj0yIHNjZW5lY3V0PTQwIGludHJhX3JlZnJlc2g9MCBy'
      'Y19sb29rYWhlYWQ9NDAgcmM9Y3JmIG1idHJlZT0xIGNyZj0yMy4wIHFjb21wPTAuNjAgcXBtaW49MCBxcG1heD02'
      'OSBxcHN0ZXA9NCBpcF9yYXRpbz0xLjQwIGFxPTE6MS4wMACAAAAAG2WIhAAU//7s2n4FNwxW+fXTIb3gALcrj4CW'
      'fQAAAAlBmiFsQS/+tcA=',
    );
    final preview = await openPromoPreview(bytes);
    final url = preview.controller.dataSource;
    expect(Uri.parse(url).scheme, 'blob');

    final video = web.document.createElement('video') as web.HTMLVideoElement;
    try {
      final response = await web.window.fetch(url.toJS).toDart;
      expect(response.headers.get('content-type'), 'video/mp4');
      expect(Uint8List.view((await response.arrayBuffer().toDart).toDart), bytes);
      final decoded = Completer<void>();
      video.addEventListener('loadeddata', ((web.Event _) {
        if (!decoded.isCompleted) decoded.complete();
      }).toJS);
      video.addEventListener('error', ((web.Event _) {
        if (!decoded.isCompleted) decoded.completeError(StateError('Browser rejected MP4'));
      }).toJS);
      video.preload = 'auto';
      video.src = url;
      video.load();
      await decoded.future.timeout(const Duration(seconds: 10));
      expect(video.videoWidth, 32);
      expect(video.duration, closeTo(1, 0.05));
    } finally {
      video.removeAttribute('src');
      video.load();
      await preview.controller.dispose();
      await preview.release();
    }
    await expectLater(web.window.fetch(url.toJS).toDart, throwsA(anything));
  });
}
