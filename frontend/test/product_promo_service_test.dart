import 'dart:convert';
import 'dart:typed_data';

import 'package:crypto/crypto.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:frontend/services/content_job_service.dart';
import 'package:frontend/services/soloforge_session_service.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

class OfflineOwner extends SoloForgeSessionService {
  @override
  Future<Map<String, String>> authorizationHeaders() async =>
      {'Authorization': 'Bearer offline-owner-v2'};
}

void main() {
  final media = Uint8List.fromList([0, 0, 0, 24, 102, 116, 121, 112]);
  final digest = sha256.convert(media).toString();
  ContentJobService service(MockClient client) => ContentJobService(
      client: client, sessionService: OfflineOwner());

  for (final method in ['GET', 'POST', 'PUT']) {
    test('$method promo request carries owner auth and exact revision', () async {
      final body = {'revision': 3, 'sha256': digest, 'approved': true};
      final sut = service(MockClient((request) async {
        expect(request.method, method);
        expect(request.url.path, '/v1/content-jobs/job/local-promo/review');
        expect(request.headers['Authorization'], 'Bearer offline-owner-v2');
        if (method != 'GET') expect(jsonDecode(request.body), body);
        return http.Response('{"id":"job"}', 200);
      }));
      expect(await sut.promoAction('job/local-promo/review', method: method,
          body: method == 'GET' ? null : body), {'id': 'job'});
    });
  }

  for (final mode in ['preview', 'export', 'original']) {
    test('$mode fetch verifies body and header digest without public URL', () async {
      final sut = service(MockClient((request) async {
        expect(request.headers['Authorization'], 'Bearer offline-owner-v2');
        expect(request.url.path, '/v1/content-jobs/job/local-promo/${mode == 'original' ? 'original' : 'video'}');
        if (mode != 'original') expect(request.url.queryParameters['export'], '${mode == 'export'}');
        return http.Response.bytes(media, 200, headers: {'x-content-sha256': digest});
      }));
      expect(await sut.promoVideo('job', digest,
          export: mode == 'export', original: mode == 'original'), media);
    });
  }

  for (final failure in ['changed body', 'missing header', 'wrong header', 'stale expected hash']) {
    test('rejects $failure before playback/export', () async {
      final sut = service(MockClient((_) async => http.Response.bytes(
        failure == 'changed body' ? [1, 2, 3] : media, 200,
        headers: failure == 'missing header' ? {} : {
          'x-content-sha256': failure == 'wrong header' ? 'bad' : digest,
        },
      )));
      await expectLater(sut.promoVideo('job', failure == 'stale expected hash' ? 'old' : digest,
          export: true), throwsFormatException);
    });
  }

  for (final status in [401, 409, 503]) {
    test('propagates $status without retrying', () async {
      var calls = 0;
      final sut = service(MockClient((_) async {
        calls++;
        return http.Response('{"detail":"Refresh and review current artifact"}', status);
      }));
      await expectLater(sut.promoVideo('job', digest, export: true),
          status == 401 ? throwsA(isA<ContentJobAuthException>()) : throwsException);
      expect(calls, 1);
    });
  }

  test('malformed action response is not accepted as a job', () async {
    final sut = service(MockClient((_) async => http.Response('not json', 200)));
    await expectLater(sut.promoAction('local-promo/jobs'), throwsFormatException);
  });
}
