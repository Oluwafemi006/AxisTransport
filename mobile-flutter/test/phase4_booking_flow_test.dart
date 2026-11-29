import 'package:axis_transport_flutter/core/api_client.dart';
import 'package:axis_transport_flutter/core/models.dart';
import 'package:axis_transport_flutter/core/session.dart';
import 'package:axis_transport_flutter/core/session_store.dart';
import 'package:axis_transport_flutter/core/theme/axis_theme.dart';
import 'package:axis_transport_flutter/core/widgets/widgets.dart';
import 'package:axis_transport_flutter/features/bookings/application/booking_draft.dart';
import 'package:axis_transport_flutter/features/auth/login_screen.dart';
import 'package:axis_transport_flutter/features/auth/register_screen.dart';
import 'package:axis_transport_flutter/features/bookings/presentation/booking_review_screen.dart';
import 'package:axis_transport_flutter/features/home/home_screen.dart';
import 'package:axis_transport_flutter/features/passengers/domain/passenger.dart';
import 'package:axis_transport_flutter/features/passengers/presentation/passengers_screen.dart';
import 'package:axis_transport_flutter/features/seats/presentation/seat_selection_screen.dart';
import 'package:axis_transport_flutter/features/tickets/ticket_screen.dart';
import 'package:axis_transport_flutter/features/trips/domain/segment_offer.dart';
import 'package:axis_transport_flutter/features/trips/domain/trip_search.dart';
import 'package:axis_transport_flutter/features/trips/presentation/trip_results_screen.dart';
import 'package:axis_transport_flutter/features/trips/presentation/trip_search_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import 'support/layout_audit.dart';
import 'package:intl/date_symbol_data_local.dart';
import 'package:pretty_qr_code/pretty_qr_code.dart';

class _MemStore extends SessionStore {
  @override
  Future<void> setActiveClient(int userId) async {}

  @override
  Future<List<Ticket>> readCachedTickets() async => [];

  @override
  Future<void> cacheTickets(List<Ticket> tickets) async {}

  @override
  Future<Ticket?> findCachedTicket(int ticketId) async => null;
}

class _Phase4Api extends ApiClient {
  _Phase4Api({this.failNetwork = false}) : super(store: _MemStore());

  final bool failNetwork;

  @override
  Future<User> me() async => const User(
    id: 1,
    username: 'koffi',
    firstName: 'Koffi',
    lastName: 'Mensah',
    phone: '+2290197000000',
    role: 'CLIENT',
  );

  @override
  Future<List<Place>> locations() async {
    if (failNetwork) throw ApiException('Hors connexion');
    return const [
      Place(id: 1, name: 'Parakou', address: ''),
      Place(id: 2, name: 'Cotonou', address: ''),
    ];
  }

  @override
  Future<List<Trip>> trips() async {
    if (failNetwork) throw ApiException('Hors connexion');
    return [_sampleTrip];
  }

  @override
  Future<List<SegmentOffer>> segments(SegmentDirection direction) async {
    if (failNetwork) throw ApiException('Hors connexion');
    return const [
      SegmentOffer(
        originId: 1,
        origin: 'Parakou',
        destinationId: 3,
        destination: 'Savè',
        priceFcfa: 4500,
        lineOrigin: 'Parakou',
      ),
    ];
  }

  /// Comme le serveur : tarif du tronçon demandé, sinon celui du parcours entier.
  @override
  Future<Trip> trip(int tripId, {int? originId, int? destinationId}) async {
    if (originId != 1 || destinationId != 3) return _sampleTrip;
    return Trip(
      id: _sampleTrip.id,
      route: _sampleTrip.route,
      departureAt: _sampleTrip.departureAt,
      status: _sampleTrip.status,
      statusDisplay: _sampleTrip.statusDisplay,
      note: _sampleTrip.note,
      availableSeats: _sampleTrip.availableSeats,
      currentFare: const Fare(
        id: 2,
        name: 'TEST tronçon',
        amount: 4500,
        currency: 'XOF',
      ),
    );
  }

  @override
  Future<List<Trip>> searchTrips(TripSearch search) async {
    if (failNetwork) throw ApiException('Hors connexion');
    return [_sampleTrip];
  }

  @override
  Future<List<Seat>> seats(int tripId) async {
    if (failNetwork) throw ApiException('Hors connexion');
    return const [
      Seat(id: 1, number: '1A', status: 'AVAILABLE', row: 1, column: 1),
      Seat(id: 2, number: '1B', status: 'PAID', row: 1, column: 2),
      Seat(id: 3, number: '1C', status: 'AVAILABLE', row: 1, column: 3),
      Seat(id: 4, number: '1D', status: 'AVAILABLE', row: 1, column: 4),
    ];
  }

  @override
  Future<List<PaymentMethod>> paymentMethods() async => const [
    PaymentMethod(
      id: 2,
      code: 'FEDAPAY',
      label: 'FedaPay',
      active: true,
      online: true,
    ),
  ];

  @override
  Future<List<PaymentQuote>> tripPaymentQuotes({
    required int tripId,
    int passengers = 1,
    int? originId,
    int? destinationId,
  }) async => [
    PaymentQuote(
      paymentMethod: 2,
      amount: 7500 * passengers,
      feeAmount: 0,
      total: 7500 * passengers,
      currency: 'XOF',
    ),
  ];

  @override
  Future<List<Ticket>> tickets() async => [];
}

final _sampleTrip = Trip(
  id: 10,
  route: const RouteInfo(
    id: 1,
    label: 'Parakou → Cotonou',
    origin: Place(id: 1, name: 'Parakou', address: ''),
    destination: Place(id: 2, name: 'Cotonou', address: ''),
    stops: [
      RouteStopInfo(id: 1, name: 'Parakou', position: 1),
      RouteStopInfo(id: 3, name: 'Savè', position: 2),
      RouteStopInfo(id: 2, name: 'Cotonou', position: 3),
    ],
  ),
  departureAt: DateTime(2026, 10, 30, 8, 0),
  status: 'SCHEDULED',
  statusDisplay: 'Programmé',
  note: '',
  availableSeats: 23,
  vehicleName: 'Bus Climatisé',
  currentFare: const Fare(
    id: 1,
    name: 'Standard',
    amount: 7500,
    currency: 'XOF',
  ),
);

void main() {
  setUpAll(() => initializeDateFormatting('fr_FR'));

  group('Phase 4 — Refonte des 5 écrans du parcours de réservation', () {
    testWidgets('1. Accueil + recherche (Main.html) : bandeau, services et recherche', (
      tester,
    ) async {
      await tester.pumpWidget(
        ProviderScope(
          overrides: [apiClientProvider.overrideWithValue(_Phase4Api())],
          child: MaterialApp(
            theme: AxisTheme.light(),
            home: const Scaffold(body: HomeScreen()),
          ),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.text('Où voyagez-vous aujourd’hui ?'), findsOneWidget);
      expect(find.text('Embarquement 30 min avant le départ'), findsOneWidget);
      expect(find.text('Louer un véhicule'), findsOneWidget);
      expect(find.text('Suivre un colis'), findsOneWidget);
      expect(find.text('Mes billets'), findsOneWidget);
      expect(find.text('Rechercher les trajets'), findsOneWidget);
      expect(find.byType(AxisLogo), findsOneWidget);

      await tester.tap(find.byTooltip('Notifications'));
      await tester.pump();
      expect(find.text('Aucune notification'), findsOneWidget);
      await tester.scrollUntilVisible(
        find.text('Parakou → Savè'),
        200,
        scrollable: find.byType(Scrollable).first,
      );
      expect(find.text('Parakou → Savè'), findsOneWidget);
    });

    testWidgets('2. Résultats (Resultats.html) : embarquement (départ - 30 min), RouteStopsBar et StatusChip', (
      tester,
    ) async {
      final search = TripSearch(
        originId: 1,
        destinationId: 2,
        date: DateTime(2026, 10, 30),
        passengers: 1,
      );
      await tester.pumpWidget(
        ProviderScope(
          overrides: [apiClientProvider.overrideWithValue(_Phase4Api())],
          child: MaterialApp(
            theme: AxisTheme.light(),
            home: TripResultsScreen(search: search),
          ),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.text('08:00'), findsOneWidget);
      expect(find.text('Embarquement 07:30'), findsOneWidget);
      expect(find.byType(RouteStopsBar), findsOneWidget);
      expect(find.text('23 places libres'), findsOneWidget);
      expect(find.text('Choisir ce trajet'), findsOneWidget);
      expect(find.text('Départ de Parakou à 08:00'), findsOneWidget);
      expect(find.textContaining('TTC'), findsNothing);
    });

    testWidgets('2a. Résultats depuis un arrêt intermédiaire : aucune heure de passage inventée', (
      tester,
    ) async {
      final search = TripSearch(
        originId: 3,
        destinationId: 2,
        date: DateTime(2026, 10, 30),
        passengers: 1,
      );
      await tester.pumpWidget(
        ProviderScope(
          overrides: [apiClientProvider.overrideWithValue(_Phase4Api())],
          child: MaterialApp(
            theme: AxisTheme.light(),
            home: TripResultsScreen(search: search),
          ),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.text('Départ de Parakou à 08:00'), findsOneWidget);
      expect(find.textContaining('Embarquement 07:30'), findsNothing);
      // Serveur sans « online_sale » : montée intermédiaire non réservable, contact de l'agence.
      expect(find.text('Ce trajet ne se réserve pas en ligne. Contactez l’agence.'), findsOneWidget);
      expect(find.text('Choisir ce trajet'), findsNothing);
      expect(find.text('Contactez l’agence'), findsOneWidget);
    });

    testWidgets('2b. Résultats (Resultats.html) : erreur réseau affiche EmptyState et bouton Réessayer', (
      tester,
    ) async {
      final search = TripSearch(
        originId: 1,
        destinationId: 2,
        date: DateTime(2026, 10, 30),
        passengers: 1,
      );
      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            apiClientProvider.overrideWithValue(_Phase4Api(failNetwork: true)),
          ],
          child: MaterialApp(
            theme: AxisTheme.light(),
            home: TripResultsScreen(search: search),
          ),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.byType(EmptyState), findsOneWidget);
      expect(find.text('Réessayer'), findsOneWidget);
    });

    testWidgets('2c. Passagers : le brouillon garde le tarif du tronçon choisi, pas celui du parcours entier', (
      tester,
    ) async {
      final container = ProviderContainer(
        overrides: [apiClientProvider.overrideWithValue(_Phase4Api())],
      );
      addTearDown(container.dispose);

      // Brouillon périmé au prix du parcours entier : la réponse du serveur prime.
      container.read(bookingDraftProvider.notifier).start(_sampleTrip);

      await tester.pumpWidget(
        UncontrolledProviderScope(
          container: container,
          child: MaterialApp(
            theme: AxisTheme.light(),
            home: const PassengersScreen(
              tripId: 10,
              originId: 1,
              destinationId: 3,
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();

      final draft = container.read(bookingDraftProvider);
      expect(draft.trip?.currentFare?.amount, 4500);
      expect(find.text('Parakou → Savè'), findsOneWidget);
      expect(find.text('Parakou → Cotonou'), findsNothing);
      expect(draft.originId, 1);
      expect(draft.destinationId, 3);
    });

    testWidgets('3. Choix du siège (Siege.html) : SeatMap alimenté par les sièges API', (
      tester,
    ) async {
      final container = ProviderContainer(
        overrides: [apiClientProvider.overrideWithValue(_Phase4Api())],
      );
      addTearDown(container.dispose);

      container.read(bookingDraftProvider.notifier).start(_sampleTrip);
      container.read(bookingDraftProvider.notifier).setPassengers(const [
        Passenger(
          id: 'p1',
          fullName: 'Koffi Mensah',
          phone: '97000000',
          type: PassengerType.adult,
        ),
      ]);

      await tester.pumpWidget(
        UncontrolledProviderScope(
          container: container,
          child: MaterialApp(
            theme: AxisTheme.light(),
            home: const SeatSelectionScreen(tripId: 10),
          ),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.text('Choisissez votre siège'), findsOneWidget);
      expect(find.byType(SeatMap), findsOneWidget);
      expect(find.text('Aucun siège choisi'), findsOneWidget);

      await tester.tap(find.text('1A'));
      await tester.pumpAndSettle();

      expect(find.text('Siège 1A · 1 passager'), findsOneWidget);
      expect(find.text('Continuer'), findsOneWidget);
    });

    testWidgets('4. Récapitulatif + paiement (Recap.html) : Mobile Money et aucune mention de taxe', (
      tester,
    ) async {
      final container = ProviderContainer(
        overrides: [apiClientProvider.overrideWithValue(_Phase4Api())],
      );
      addTearDown(container.dispose);

      container.read(bookingDraftProvider.notifier).start(_sampleTrip);
      container.read(bookingDraftProvider.notifier).setPassengers(const [
        Passenger(
          id: 'p1',
          fullName: 'Koffi Mensah',
          phone: '97000000',
          type: PassengerType.adult,
        ),
      ]);
      container.read(bookingDraftProvider.notifier).assignSeat(
        'p1',
        const Seat(id: 1, number: '1A', status: 'AVAILABLE'),
      );

      await tester.pumpWidget(
        UncontrolledProviderScope(
          container: container,
          child: MaterialApp(
            theme: AxisTheme.light(),
            home: const BookingReviewScreen(tripId: 10),
          ),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.text('Récapitulatif'), findsOneWidget);
      expect(find.text('Mobile Money'), findsOneWidget);
      expect(find.text('Validation sur votre téléphone'), findsOneWidget);
      expect(find.text('FedaPay'), findsNothing);
      expect(
        find.textContaining('Le billet est émis'),
        findsOneWidget,
      );
      expect(find.textContaining('TVA'), findsNothing);
      expect(find.textContaining('TTC'), findsNothing);
      expect(find.text('Siège 1A'), findsOneWidget);
    });

    testWidgets('4b. Récapitulatif depuis un arrêt intermédiaire : départ du bus, sans heure de passage', (
      tester,
    ) async {
      final container = ProviderContainer(
        overrides: [apiClientProvider.overrideWithValue(_Phase4Api())],
      );
      addTearDown(container.dispose);

      container.read(bookingDraftProvider.notifier).start(_sampleTrip, originId: 3, destinationId: 2);
      container.read(bookingDraftProvider.notifier).setPassengers(const [
        Passenger(
          id: 'p1',
          fullName: 'Koffi Mensah',
          phone: '97000000',
          type: PassengerType.adult,
        ),
      ]);
      container.read(bookingDraftProvider.notifier).assignSeat(
        'p1',
        const Seat(id: 1, number: '1A', status: 'AVAILABLE'),
      );

      await tester.pumpWidget(
        UncontrolledProviderScope(
          container: container,
          child: MaterialApp(
            theme: AxisTheme.light(),
            home: const BookingReviewScreen(tripId: 10),
          ),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.text('DÉPART DE PARAKOU'), findsOneWidget);
      expect(find.text('EMBARQUEMENT'), findsNothing);
    });

    testWidgets('5. Billet QR (Billet.html) : carte d’embarquement, QR, embarquement et mentions légales', (
      tester,
    ) async {
      final ticket = Ticket(
        id: 99,
        reference: 'AX-2026-00142',
        trip: _sampleTrip,
        seat: const Seat(id: 1, number: '1A', status: 'PAID'),
        passengerName: 'Koffi Mensah',
        passengerPhone: '97000000',
        status: 'ISSUED',
        statusDisplay: 'Ticket émis',
        qrToken: 'qr-token-test-99',
        amount: 7500,
        currency: 'XOF',
        printInfo: const TicketPrintInfo(
          paid: true,
          paymentMode: 'Mobile Money',
          priceInclTax: 7500,
          agency: AgencyInfo(
            legalName: 'TEST Transport SARL',
            ifu: 'TEST-IFU-001',
            rccm: 'TEST-RCCM-001',
          ),
        ),
      );

      await tester.pumpWidget(
        ProviderScope(
          overrides: [apiClientProvider.overrideWithValue(_Phase4Api())],
          child: MaterialApp(
            theme: AxisTheme.light(),
            home: TicketScreen(ticketId: 99, initialTicket: ticket),
          ),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.text('Votre billet'), findsOneWidget);
      expect(find.text('Payé · Valide'), findsOneWidget);
      expect(find.text('PARAKOU'), findsOneWidget);
      expect(find.text('COTONOU'), findsOneWidget);
      expect(find.text('08:00'), findsOneWidget);
      expect(find.text('07:30'), findsOneWidget);
      expect(find.byType(PrettyQrView), findsOneWidget);
      expect(find.text('N° AX-2026-00142'), findsOneWidget);
      expect(find.textContaining('TVA'), findsNothing);
      expect(find.textContaining('TTC'), findsNothing);
      expect(
        find.text('Raison sociale : TEST Transport SARL'),
        findsOneWidget,
      );
      expect(find.text('PDF'), findsOneWidget);
      expect(find.text('Partager'), findsOneWidget);
    });
  });

  // Affichage bord à bord (Android 15 et plus) : barre d'état de 48 et barre de navigation de 34 simulées.
  group('Marges du système (barre haute 48, barre basse 34)', () {
    void simulate(WidgetTester tester, {required double top, required double bottom}) {
      // 800 × 800 de large, comme les autres tests de ce fichier : seule la marge du système change.
      tester.view.physicalSize = const Size(2400, 2400);
      tester.view.devicePixelRatio = 3.0;
      tester.view.padding = FakeViewPadding(top: top * 3, bottom: bottom * 3);
      tester.view.viewPadding = FakeViewPadding(top: top * 3, bottom: bottom * 3);
      addTearDown(tester.view.reset);
    }

    final search = TripSearch(originId: 1, destinationId: 2, date: DateTime(2026, 10, 30), passengers: 1);

    Future<void> openResults(WidgetTester tester) async {
      await tester.pumpWidget(ProviderScope(
        overrides: [apiClientProvider.overrideWithValue(_Phase4Api())],
        child: MaterialApp(theme: AxisTheme.light(), home: TripResultsScreen(search: search)),
      ));
      await tester.pumpAndSettle();
    }

    testWidgets('résultats : la flèche de retour passe sous la barre d’état', (tester) async {
      simulate(tester, top: 48, bottom: 34);
      await openResults(tester);
      expect(tester.getTopLeft(find.byTooltip('Retour')).dy, greaterThanOrEqualTo(48));
    });

    testWidgets('résultats : sans barre, la mise en page ne change pas', (tester) async {
      simulate(tester, top: 0, bottom: 0);
      await openResults(tester);
      expect(tester.getTopLeft(find.byTooltip('Retour')).dy, lessThan(48));
    });

    ProviderContainer draft({bool withSeat = false}) {
      final container = ProviderContainer(overrides: [apiClientProvider.overrideWithValue(_Phase4Api())]);
      addTearDown(container.dispose);
      container.read(bookingDraftProvider.notifier).start(_sampleTrip);
      container.read(bookingDraftProvider.notifier).setPassengers(const [
        Passenger(id: 'p1', fullName: 'Koffi Mensah', phone: '97000000', type: PassengerType.adult),
      ]);
      if (withSeat) {
        container.read(bookingDraftProvider.notifier).assignSeat('p1', const Seat(id: 1, number: '1A', status: 'AVAILABLE'));
      }
      return container;
    }

    Future<double> lowestButtonBottom(WidgetTester tester, Widget home, ProviderContainer container) async {
      await tester.pumpWidget(UncontrolledProviderScope(
        container: container,
        child: MaterialApp(theme: AxisTheme.light(), home: home),
      ));
      await tester.pumpAndSettle();
      final buttons = find.byType(AxisButton);
      expect(buttons, findsWidgets);
      return buttons.evaluate().map((element) => tester.getBottomLeft(find.byWidget(element.widget)).dy).reduce((a, b) => a > b ? a : b);
    }

    testWidgets('sièges : le bouton du bas reste au-dessus de la barre de navigation', (tester) async {
      simulate(tester, top: 48, bottom: 34);
      final bottom = await lowestButtonBottom(tester, const SeatSelectionScreen(tripId: 10), draft());
      expect(bottom, lessThanOrEqualTo(800 - 34));
    });

    testWidgets('récapitulatif : le bouton du bas reste au-dessus de la barre de navigation', (tester) async {
      simulate(tester, top: 48, bottom: 34);
      final bottom = await lowestButtonBottom(tester, const BookingReviewScreen(tripId: 10), draft(withSeat: true));
      expect(bottom, lessThanOrEqualTo(800 - 34));
    });

    // Constaté sur téléphone (TECNO KM5) : le titre passait sous l'heure et l'encoche.
    testWidgets('sièges : le titre passe sous la barre d’état', (tester) async {
      simulate(tester, top: 48, bottom: 34);
      await lowestButtonBottom(tester, const SeatSelectionScreen(tripId: 10), draft());
      expect(tester.getTopLeft(find.text('Choisissez votre siège').first).dy, greaterThanOrEqualTo(48));
    });

    testWidgets('récapitulatif : le titre passe sous la barre d’état', (tester) async {
      simulate(tester, top: 48, bottom: 34);
      await lowestButtonBottom(tester, const BookingReviewScreen(tripId: 10), draft(withSeat: true));
      expect(tester.getTopLeft(find.text('Récapitulatif').first).dy, greaterThanOrEqualTo(48));
    });
  });


  group('Audit des largeurs (320, 360, 390 ; texte 1,0 et 1,3)', () {
    ProviderContainer draft({bool withSeat = false}) {
      final container = ProviderContainer(overrides: [apiClientProvider.overrideWithValue(_Phase4Api())]);
      addTearDown(container.dispose);
      container.read(bookingDraftProvider.notifier).start(_sampleTrip);
      container.read(bookingDraftProvider.notifier).setPassengers(const [
        Passenger(id: 'p1', fullName: 'Koffi Mensah', phone: '97000000', type: PassengerType.adult),
      ]);
      if (withSeat) {
        container.read(bookingDraftProvider.notifier).assignSeat('p1', const Seat(id: 1, number: '1A', status: 'AVAILABLE'));
      }
      return container;
    }

    Widget scoped(Widget home, [ProviderContainer? container]) => container == null
        ? ProviderScope(
            overrides: [apiClientProvider.overrideWithValue(_Phase4Api())],
            child: MaterialApp(theme: AxisTheme.light(), home: home),
          )
        : UncontrolledProviderScope(container: container, child: MaterialApp(theme: AxisTheme.light(), home: home));

    final screens = <String, Widget Function()>{
      'accueil': () => scoped(const Scaffold(body: HomeScreen())),
      'résultats': () => scoped(TripResultsScreen(search: TripSearch(originId: 1, destinationId: 2, date: DateTime(2026, 10, 30), passengers: 1))),
      'passagers': () => scoped(const PassengersScreen(tripId: 10, originId: 1, destinationId: 3), draft()),
      'sièges': () => scoped(const SeatSelectionScreen(tripId: 10), draft()),
      'récapitulatif': () => scoped(const BookingReviewScreen(tripId: 10), draft(withSeat: true)),
      'billet': () => scoped(TicketScreen(
            ticketId: 99,
            initialTicket: Ticket(
              id: 99, reference: 'AX-2026-00142', trip: _sampleTrip,
              seat: const Seat(id: 1, number: '1A', status: 'PAID'),
              passengerName: 'Koffi Mensah', passengerPhone: '97000000', status: 'ISSUED',
              statusDisplay: 'Ticket émis', qrToken: 'qr-token-test-99', amount: 7500, currency: 'XOF',
            ),
          )),
    };
    for (final entry in screens.entries) {
      testWidgets('${entry.key} : aucun débordement', (tester) async {
        expect(await layoutOverflows(tester, entry.value), isEmpty);
      });
    }
  });

  // Remarque de relecture (téléphone Android bord à bord) : sur tout le parcours de commande, aucun texte ne doit passer
  // sous la barre d'état ni aucun bouton fixe sous la barre de navigation. Barres simulées : 48 en haut, 34 en bas.
  group('Parcours de commande et connexion : barres du système respectées (48 / 34)', () {
    void simulate(WidgetTester tester) {
      tester.view.physicalSize = const Size(1170, 2400);
      tester.view.devicePixelRatio = 3.0;
      tester.view.padding = const FakeViewPadding(top: 48 * 3, bottom: 34 * 3);
      tester.view.viewPadding = const FakeViewPadding(top: 48 * 3, bottom: 34 * 3);
      addTearDown(tester.view.reset);
    }

    ProviderContainer draft({bool withSeat = false}) {
      final container = ProviderContainer(overrides: [apiClientProvider.overrideWithValue(_Phase4Api())]);
      addTearDown(container.dispose);
      container.read(bookingDraftProvider.notifier).start(_sampleTrip);
      container.read(bookingDraftProvider.notifier).setPassengers(const [
        Passenger(id: 'p1', fullName: 'Koffi Mensah', phone: '97000000', type: PassengerType.adult),
      ]);
      if (withSeat) {
        container.read(bookingDraftProvider.notifier).assignSeat('p1', const Seat(id: 1, number: '1A', status: 'AVAILABLE'));
      }
      return container;
    }

    Widget scoped(Widget home, [ProviderContainer? container]) => container == null
        ? ProviderScope(
            overrides: [apiClientProvider.overrideWithValue(_Phase4Api())],
            child: MaterialApp(theme: AxisTheme.light(), home: home),
          )
        : UncontrolledProviderScope(container: container, child: MaterialApp(theme: AxisTheme.light(), home: home));

    final screens = <String, Widget Function()>{
      'connexion': () => scoped(const LoginScreen()),
      'inscription': () => scoped(const RegisterScreen()),
      'recherche': () => scoped(const TripSearchScreen()),
      'résultats': () => scoped(TripResultsScreen(search: TripSearch(originId: 1, destinationId: 2, date: DateTime(2026, 10, 30), passengers: 1))),
      'passagers': () => scoped(const PassengersScreen(tripId: 10, originId: 1, destinationId: 3), draft()),
      'sièges': () => scoped(const SeatSelectionScreen(tripId: 10), draft()),
      'récapitulatif': () => scoped(const BookingReviewScreen(tripId: 10), draft(withSeat: true)),
      'billet': () => scoped(TicketScreen(
            ticketId: 99,
            initialTicket: Ticket(
              id: 99, reference: 'AX-2026-00142', trip: _sampleTrip,
              seat: const Seat(id: 1, number: '1A', status: 'PAID'),
              passengerName: 'Koffi Mensah', passengerPhone: '97000000', status: 'ISSUED',
              statusDisplay: 'Ticket émis', qrToken: 'qr-token-test-99', amount: 7500, currency: 'XOF',
            ),
          )),
    };

    for (final entry in screens.entries) {
      testWidgets('${entry.key} : rien sous la barre d’état ni sous la barre de navigation', (tester) async {
        simulate(tester);
        await tester.pumpWidget(entry.value());
        await tester.pumpAndSettle();
        final height = tester.view.physicalSize.height / tester.view.devicePixelRatio;
        final underStatusBar = <String>[];
        for (final element in find.byType(Text).evaluate()) {
          final box = element.renderObject as RenderBox?;
          if (box == null || !box.hasSize || !box.attached) continue;
          final top = box.localToGlobal(Offset.zero).dy;
          if (top >= 0 && top < 48) underStatusBar.add('${(element.widget as Text).data ?? '(texte)'} à $top');
        }
        expect(underStatusBar, isEmpty, reason: 'textes sous la barre d’état');
        // Boutons fixes (hors zone qui défile) : entièrement au-dessus de la barre de navigation.
        final underNavigationBar = <String>[];
        for (final element in find.byType(AxisButton).evaluate()) {
          if (find.ancestor(of: find.byWidget(element.widget), matching: find.byType(Scrollable)).evaluate().isNotEmpty) continue;
          final box = element.renderObject as RenderBox;
          final bottom = box.localToGlobal(Offset(0, box.size.height)).dy;
          if (bottom > height - 34) underNavigationBar.add('${(element.widget as AxisButton).label} jusqu’à $bottom');
        }
        expect(underNavigationBar, isEmpty, reason: 'boutons sous la barre de navigation');
      });
    }
  });
}
