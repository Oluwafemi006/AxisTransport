import 'package:axis_transport_flutter/core/api_client.dart';
import 'package:axis_transport_flutter/core/models.dart';
import 'package:axis_transport_flutter/core/session.dart';
import 'package:axis_transport_flutter/core/session_store.dart';
import 'package:axis_transport_flutter/core/widgets/axis_bottom_nav.dart';
import 'package:axis_transport_flutter/features/auth/forced_password_screen.dart';
import 'package:axis_transport_flutter/router.dart';
import 'package:axis_transport_flutter/features/clients/clients_screen.dart';
import 'package:axis_transport_flutter/features/parcels/staff_parcel_search_screen.dart';
import 'package:axis_transport_flutter/features/profile/edit_profile_screen.dart';
import 'package:axis_transport_flutter/features/sales/sell_ticket_screen.dart';
import 'package:axis_transport_flutter/features/staff/presentation/boardings_screen.dart';
import 'package:axis_transport_flutter/features/staff/presentation/controller_parcel_screen.dart';
import 'package:axis_transport_flutter/features/staff/presentation/manifest_screen.dart';
import 'package:axis_transport_flutter/features/staff/presentation/controller_scanner_screen.dart';
import 'package:axis_transport_flutter/main.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:intl/date_symbol_data_local.dart';

/// Stockage en mémoire qui retient l'espace local actif (client ou personnel).
class _Store extends SessionStore {
  String? owner;

  @override
  Future<void> setActiveClient(int userId) async => owner = 'client:$userId';

  @override
  Future<void> setActiveStaff(int userId) async => owner = 'staff:$userId';

  @override
  Future<List<Ticket>> readCachedTickets() async => [];

  @override
  Future<void> cacheTickets(List<Ticket> tickets) async {}

  @override
  Future<void> cacheUser(User user) async {}

  @override
  Future<User?> readCachedUser() async => null;

  @override
  Future<void> clearTokens() async => owner = null;
}

/// Faux serveur : `role` nul = personne n'est connecté ; `/auth/me/` renvoie ce rôle.
class _Api extends ApiClient {
  _Api({this.role, this.mustChange = false}) : super(store: _Store());

  String? role;
  bool mustChange;

  _Store get memory => store as _Store;

  @override
  Future<void> login(String username, String password) async {}

  @override
  Future<void> logout() => store.clearTokens();

  @override
  Future<User> me() async {
    if (role == null) throw ApiException('Non connecté', statusCode: 401);
    return User(
      id: 7,
      username: 'agent',
      firstName: 'Awa',
      lastName: '',
      phone: '',
      role: role!,
      mustChangePassword: mustChange,
    );
  }

  @override
  Future<List<Trip>> trips() async => [];

  @override
  Future<List<Ticket>> tickets() async => [];

  @override
  Future<List<Place>> locations() async => [];

  @override
  Future<Map<String, dynamic>> saleOptions() async => {'trips': <dynamic>[]};

  @override
  Future<List<dynamic>> manifestTrips() async => [];

  @override
  Future<Map<String, dynamic>> staffClients(String query) async => {
    'results': [
      <String, dynamic>{'phone': '0190000000', 'name': 'TEST Koffi', 'tickets': 1, 'parcels': 0},
    ],
  };

  @override
  Future<Map<String, dynamic>> staffClient(String phone) async => {
    'phone': phone,
    'name': 'TEST Koffi',
    'tickets': <Map<String, dynamic>>[],
    'parcels': <Map<String, dynamic>>[],
  };
}

Future<void> _tap(WidgetTester tester, Finder finder) async {
  await tester.ensureVisible(finder);
  await tester.pumpAndSettle();
  await tester.tap(finder);
  await tester.pumpAndSettle();
}

Future<_Api> _open(WidgetTester tester, {String? role, bool mustChange = false}) async {
  // Chaque test repart de l'accueil : le routeur est commun à toute l'application.
  resetAxisRouter();
  final api = _Api(role: role, mustChange: mustChange);
  await tester.pumpWidget(
    ProviderScope(
      overrides: [apiClientProvider.overrideWithValue(api)],
      child: const AxisTransportApp(),
    ),
  );
  await tester.pumpAndSettle();
  return api;
}

void main() {
  setUpAll(() => initializeDateFormatting('fr_FR'));

  testWidgets('un compte ADMIN est refusé : écran de connexion avec le message, pas d’espace du personnel', (tester) async {
    await _open(tester, role: 'ADMIN');
    expect(find.text('Scanner un billet'), findsNothing);
    expect(find.text('Vendre'), findsNothing);
    expect(find.byKey(const Key('admin-refused-banner')), findsOneWidget);
  });

  testWidgets(
    'un client arrive sur l’interface client, sans Scanner ni Vendre',
    (tester) async {
      final api = await _open(tester, role: 'CLIENT');
      expect(find.text('Où voyagez-vous aujourd’hui ?'), findsOneWidget);
      expect(find.text('Billets'), findsOneWidget);
      expect(find.text('Colis'), findsOneWidget);
      expect(find.text('Scanner'), findsNothing);
      expect(find.text('Vendre'), findsNothing);
      expect(find.text('Scanner un billet'), findsNothing);
      expect(api.memory.owner, 'client:7');
    },
  );

  for (final role in ['CONTROLLER', 'COUNTER']) {
    testWidgets('un compte $role arrive sur l’interface du personnel', (
      tester,
    ) async {
      final api = await _open(tester, role: role);
      expect(find.text('Accueil'), findsOneWidget);
      expect(find.text('Scanner'), findsOneWidget);
      expect(find.text('Vendre'), findsOneWidget);
      expect(find.text('Profil'), findsOneWidget);
      expect(find.text('Scanner un billet'), findsOneWidget);
      // Aucun écran d'achat client dans l'interface du personnel.
      expect(find.text('Billets'), findsNothing);
      expect(find.text('Colis'), findsNothing);
      expect(find.text('Où souhaitez-vous aller ?'), findsNothing);
      expect(api.memory.owner, 'staff:7');
    });
  }

  for (final role in ['CLIENT', 'CONTROLLER']) {
    testWidgets('mot de passe provisoire ($role) : seul l’écran de changement s’ouvre', (tester) async {
      await _open(tester, role: role, mustChange: true);
      expect(find.byType(ForcedPasswordScreen), findsOneWidget);
      expect(find.byType(AxisBottomNav), findsNothing);
      expect(find.text('Scanner'), findsNothing);
      axisRouter.go(role == 'CLIENT' ? '/billets' : '/scanner');
      await tester.pumpAndSettle();
      expect(find.byType(ForcedPasswordScreen), findsOneWidget);
    });
  }

  testWidgets('écran secondaire ouvert : la barre du bas disparaît, elle revient au retour', (tester) async {
    await _open(tester, role: 'CLIENT');
    expect(find.byType(AxisBottomNav), findsOneWidget);
    for (final location in ['/billets/recherche', '/mon-profil', '/a-propos']) {
      axisRouter.push(location);
      await tester.pumpAndSettle();
      expect(find.byType(AxisBottomNav), findsNothing, reason: location);
      axisRouter.pop();
      await tester.pumpAndSettle();
      expect(find.byType(AxisBottomNav), findsOneWidget, reason: location);
    }
  });

  // Par la vraie navigation : un écran branché au mauvais endroit donnait « page introuvable » (1.0.13).
  for (final role in ['CONTROLLER', 'COUNTER']) {
    testWidgets('accueil $role : chaque bouton ouvre son écran', (tester) async {
      await _open(tester, role: role);
      for (final (button, screen) in [
        ('Clients', ClientsScreen),
        ('Manifeste', ManifestScreen),
        ('Rechercher un colis', StaffParcelSearchScreen),
        ('Enregistrer un colis', ControllerParcelScreen),
        ('Montées à confirmer', BoardingsScreen),
      ]) {
        await _tap(tester, find.text(button));
        expect(find.byType(screen), findsOneWidget, reason: button);
        axisRouter.pop();
        await tester.pumpAndSettle();
      }
      await _tap(tester, find.byKey(const Key('home-client-search')));
      expect(find.byType(ClientsScreen), findsOneWidget);
    });
  }

  testWidgets('fiche client : vente puis colis préremplis, depuis l’accueil', (tester) async {
    tester.view.physicalSize = const Size(1080, 4200);
    tester.view.devicePixelRatio = 2.0;
    addTearDown(tester.view.reset);
    await _open(tester, role: 'COUNTER');
    final container = ProviderScope.containerOf(tester.element(find.byType(AxisTransportApp)));
    for (final (button, screen) in [
      ('Vendre un billet', SellTicketScreen),
      ('Enregistrer un colis', ControllerParcelScreen),
    ]) {
      axisRouter.go('/staff');
      await tester.pumpAndSettle();
      await _tap(tester, find.text('Clients'));
      await _tap(tester, find.text('TEST Koffi'));
      await _tap(tester, find.text(button));
      expect(find.byType(screen), findsOneWidget, reason: button);
      expect(find.byType(ClientFileScreen), findsNothing);
      // Nom et numéro pris par le formulaire ouvert, une seule fois.
      expect(container.read(clientPrefillProvider), isNull, reason: button);
      expect(container.read(parcelPrefillProvider), isNull, reason: button);
    }
    expect(find.text('TEST Koffi'), findsOneWidget);
    expect(find.text('0190000000'), findsOneWidget);
  });

  testWidgets('personnel : « Modifier mon nom » s’ouvre depuis le profil', (tester) async {
    await _open(tester, role: 'COUNTER');
    await tester.tap(find.text('Profil'));
    await tester.pumpAndSettle();
    await _tap(tester, find.text('Modifier mon nom'));
    expect(find.byType(EditProfileScreen), findsOneWidget);
    expect(find.byKey(const Key('profile-photo')), findsOneWidget);
    expect(find.byKey(const Key('profile-phone')), findsNothing);
  });

  testWidgets(
    'la caméra n’est pas ouverte au lancement : le scanner n’est construit qu’à son ouverture',
    (tester) async {
      await _open(tester, role: 'CONTROLLER');
      expect(find.byType(ControllerScannerScreen), findsNothing);
      expect(find.byType(SellTicketScreen), findsNothing);
    },
  );

  testWidgets(
    'sans connexion, seul l’écran de connexion s’affiche (avec l’inscription client)',
    (tester) async {
      await _open(tester);
      expect(find.text('Scanner'), findsNothing);
      expect(find.text('Vendre'), findsNothing);
      expect(find.text('Où souhaitez-vous aller ?'), findsNothing);
      expect(find.byType(TextField), findsWidgets);
    },
  );

  testWidgets('un rôle inconnu du serveur n’ouvre aucune interface', (
    tester,
  ) async {
    final api = await _open(tester, role: 'INCONNU');
    expect(find.text('Scanner'), findsNothing);
    expect(find.text('Où souhaitez-vous aller ?'), findsNothing);
    expect(api.memory.owner, isNull);
  });

  testWidgets(
    'déconnexion du personnel : retour à la connexion, espace local refermé',
    (tester) async {
      final api = await _open(tester, role: 'CONTROLLER');
      await tester.tap(find.text('Profil'));
      await tester.pumpAndSettle();
      expect(find.text('Rôle : Contrôleur'), findsOneWidget);
      api.role = null;
      // Libellé « Déconnexion » en bas du menu du profil (lot profil et paramètres).
      await tester.scrollUntilVisible(find.text('Déconnexion'), 200, scrollable: find.byType(Scrollable).last);
      await tester.ensureVisible(find.text('Déconnexion'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Déconnexion'));
      await tester.pumpAndSettle();
      expect(find.text('Scanner'), findsNothing);
      expect(api.memory.owner, isNull);
    },
  );
}
