import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';

import 'core/models.dart';
import 'core/session.dart';
import 'features/auth/invitation_screen.dart';
import 'features/auth/login_screen.dart';
import 'features/auth/forgot_password_screen.dart';
import 'features/auth/forced_password_screen.dart';
import 'features/profile/account_screen.dart';
import 'features/auth/register_screen.dart';
import 'features/bookings/presentation/booking_review_screen.dart';
import 'features/clients/clients_screen.dart';
import 'features/home/home_screen.dart';
import 'features/parcels/parcels_screen.dart';
import 'features/parcels/staff_parcel_search_screen.dart';
import 'features/passengers/presentation/passengers_screen.dart';
import 'features/profile/profile_screen.dart';
import 'features/rentals/rentals_screen.dart';
import 'features/profile/connection_settings_screen.dart';
import 'features/profile/edit_profile_screen.dart';
import 'features/profile/delete_account_screen.dart';
import 'features/profile/profile_menu.dart';
import 'features/sales/sell_ticket_screen.dart';
import 'features/sold/sold_today_screen.dart';
import 'features/seats/presentation/seat_selection_screen.dart';
import 'features/staff/presentation/boardings_screen.dart';
import 'features/staff/presentation/controller_parcel_screen.dart';
import 'features/staff/presentation/controller_scanner_screen.dart';
import 'features/staff/presentation/manifest_screen.dart';
import 'features/staff/presentation/staff_home_screen.dart';
import 'features/staff/presentation/staff_profile_screen.dart';
import 'features/tickets/ticket_screen.dart';
import 'features/tickets/tickets_screen.dart';
import 'features/trips/domain/trip_search.dart';
import 'features/trips/presentation/trip_results_screen.dart';
import 'features/trips/presentation/trip_search_screen.dart';
import 'shared/shell.dart';
import 'staff_router.dart';

final _rootNavigatorKey = GlobalKey<NavigatorState>();

/// Écran imposé tant que le mot de passe provisoire n'est pas remplacé.
const forcedPasswordPath = '/mot-de-passe-obligatoire';

/// Connexion après une session expirée : message affiché, et adresse de l'écran à retrouver après la connexion.
String expiredLoginLocation(String current) => Uri(
  path: '/connexion',
  queryParameters: {'expiree': '1', 'retour': current},
).toString();

/// Adresse de retour acceptée après la connexion : un chemin interne de l'application seulement.
String? safeReturnLocation(String? value) {
  if (value == null ||
      value.isEmpty ||
      !value.startsWith('/') ||
      value.startsWith('//')) {
    return null;
  }
  if (value.startsWith('/connexion')) return null;
  return value;
}

/// Fonction de redirection globale de GoRouter basée sur le rôle serveur.
String? globalRoleRedirect(BuildContext context, GoRouterState state) {
  final session = sessionRouterNotifier.session;

  // Tant que la session n'est pas prête, laisser le routeur naviguer
  if (!session.ready) return null;

  final loc = state.matchedLocation;
  final isAuthRoute =
      loc == '/connexion' ||
      loc == '/login' ||
      loc == '/inscription' ||
      loc == '/mot-de-passe-oublie';
  final isInvitation = loc.startsWith('/invitation');

  // 1. Utilisateur non connecté
  if (session.user == null) {
    if (isAuthRoute || isInvitation) return null;
    // Session expirée en cours d'utilisation : message sur la connexion, puis retour à l'écran quitté.
    if (session.expired) return expiredLoginLocation(state.uri.toString());
    return '/connexion';
  }

  // 2. Utilisateur connecté
  final user = session.user!;

  // Mot de passe provisoire : seul l'écran de changement est accessible.
  if (user.mustChangePassword) {
    return loc == forcedPasswordPath ? null : forcedPasswordPath;
  }
  if (loc == forcedPasswordPath) return user.isStaff ? '/staff' : '/';

  // Empêche un utilisateur connecté d'accéder aux écrans de connexion/inscription
  if (isAuthRoute) {
    return user.isStaff ? '/staff' : '/';
  }

  // Client qui vise une route contrôleur -> accueil client
  if (user.isClient) {
    final isStaffTarget =
        loc.startsWith('/staff') || loc == '/scanner' || loc == '/vendre';
    if (isStaffTarget) {
      return '/';
    }
  }

  // Contrôleur qui vise une route client -> accueil contrôleur
  if (user.isStaff) {
    final isClientExclusiveTarget =
        loc == '/' ||
        loc.startsWith('/billets') ||
        loc.startsWith('/colis') ||
        loc.startsWith('/location') ||
        loc.startsWith('/profil') ||
        loc == '/supprimer-compte';
    if (isClientExclusiveTarget) {
      return '/staff';
    }
  }

  return null;
}

/// Routeur de l'app ; remplacé par [resetAxisRouter] quand un autre compte se connecte.
GoRouter axisRouter = buildAxisRouter();

/// Nouveau routeur vierge : aucun onglet ni écran d'un compte précédent n'est conservé.
void resetAxisRouter() {
  final previous = axisRouter;
  axisRouter = buildAxisRouter();
  previous.dispose();
}

GoRouter buildAxisRouter() => GoRouter(
  navigatorKey: _rootNavigatorKey,
  initialLocation: '/',
  refreshListenable: sessionRouterNotifier,
  redirect: globalRoleRedirect,
  routes: [
    // ── Routes publiques (communes) ──────────────────────────────────────────
    GoRoute(
      parentNavigatorKey: _rootNavigatorKey,
      path: '/connexion',
      builder: (context, state) => const LoginScreen(),
    ),
    GoRoute(
      parentNavigatorKey: _rootNavigatorKey,
      path: '/login',
      redirect: (context, state) => '/connexion',
    ),
    GoRoute(
      parentNavigatorKey: _rootNavigatorKey,
      path: '/mon-compte',
      builder: (context, state) => const AccountScreen(),
    ),
    GoRoute(
      parentNavigatorKey: _rootNavigatorKey,
      path: '/parametres-connexion',
      builder: (context, state) => const ConnectionSettingsScreen(),
    ),
    GoRoute(
      parentNavigatorKey: _rootNavigatorKey,
      path: '/supprimer-compte',
      builder: (context, state) => const DeleteAccountScreen(),
    ),
    GoRoute(
      parentNavigatorKey: _rootNavigatorKey,
      path: '/mon-profil',
      builder: (context, state) => const EditProfileScreen(),
    ),
    GoRoute(
      parentNavigatorKey: _rootNavigatorKey,
      path: '/a-propos',
      builder: (context, state) => const AboutScreen(),
    ),
    GoRoute(
      parentNavigatorKey: _rootNavigatorKey,
      path: '/aide',
      builder: (context, state) => const HelpScreen(),
    ),
    GoRoute(
      parentNavigatorKey: _rootNavigatorKey,
      path: forcedPasswordPath,
      builder: (context, state) => const ForcedPasswordScreen(),
    ),
    GoRoute(
      parentNavigatorKey: _rootNavigatorKey,
      path: '/mot-de-passe-oublie',
      builder: (context, state) => const ForgotPasswordScreen(),
    ),
    GoRoute(
      parentNavigatorKey: _rootNavigatorKey,
      path: '/inscription',
      builder: (context, state) => const RegisterScreen(),
    ),
    GoRoute(
      parentNavigatorKey: _rootNavigatorKey,
      path: '/invitation',
      builder: (context, state) =>
          InvitationScreen(token: state.uri.queryParameters['token']),
    ),

    // ── Zone 1 : Espace Client (ShellRoute avec nav client 5 onglets) ────────
    StatefulShellRoute.indexedStack(
      builder: (context, state, navigationShell) =>
          AppShell(navigationShell: navigationShell),
      branches: [
        StatefulShellBranch(
          routes: [
            GoRoute(path: '/', builder: (context, state) => const HomeScreen()),
          ],
        ),
        StatefulShellBranch(
          routes: [
            GoRoute(
              path: '/billets',
              builder: (context, state) => const TicketsScreen(),
              routes: [
                GoRoute(
                  parentNavigatorKey: _rootNavigatorKey,
                  path: 'recherche',
                  builder: (context, state) => TripSearchScreen(
                    initialSearch: TripSearch.fromQueryParameters(
                      state.uri.queryParameters,
                    ),
                  ),
                ),
                GoRoute(
                  parentNavigatorKey: _rootNavigatorKey,
                  path: 'resultats',
                  builder: (context, state) {
                    final search = TripSearch.fromQueryParameters(
                      state.uri.queryParameters,
                    );
                    return search == null
                        ? const TripSearchScreen()
                        : TripResultsScreen(search: search);
                  },
                ),
                GoRoute(
                  parentNavigatorKey: _rootNavigatorKey,
                  path: 'booking/:id',
                  redirect: (context, state) =>
                      '/billets/booking/${state.pathParameters['id']}/passagers',
                ),
                GoRoute(
                  parentNavigatorKey: _rootNavigatorKey,
                  path: 'booking/:id/passagers',
                  builder: (context, state) => PassengersScreen(
                    tripId: int.parse(state.pathParameters['id']!),
                    // Absent de l'URL (liste des départs, « Modifier ») : le brouillon décide.
                    passengerCount: int.tryParse(
                      state.uri.queryParameters['passagers'] ?? '',
                    ),
                    originId: int.tryParse(
                      state.uri.queryParameters['origin'] ?? '',
                    ),
                    destinationId: int.tryParse(
                      state.uri.queryParameters['destination'] ?? '',
                    ),
                  ),
                ),
                GoRoute(
                  parentNavigatorKey: _rootNavigatorKey,
                  path: 'booking/:id/sieges',
                  builder: (context, state) => SeatSelectionScreen(
                    tripId: int.parse(state.pathParameters['id']!),
                  ),
                ),
                GoRoute(
                  parentNavigatorKey: _rootNavigatorKey,
                  path: 'booking/:id/recapitulatif',
                  builder: (context, state) => BookingReviewScreen(
                    tripId: int.parse(state.pathParameters['id']!),
                  ),
                ),
                GoRoute(
                  parentNavigatorKey: _rootNavigatorKey,
                  path: 'ticket/:id',
                  builder: (context, state) => TicketScreen(
                    ticketId: int.parse(state.pathParameters['id']!),
                    initialTicket: state.extra as Ticket?,
                  ),
                ),
              ],
            ),
          ],
        ),
        StatefulShellBranch(
          routes: [
            GoRoute(
              path: '/location',
              builder: (context, state) => const RentalsScreen(),
            ),
          ],
        ),
        StatefulShellBranch(
          routes: [
            GoRoute(
              path: '/colis',
              builder: (context, state) => const ParcelsScreen(),
            ),
          ],
        ),
        StatefulShellBranch(
          routes: [
            GoRoute(
              path: '/profil',
              builder: (context, state) => const ProfileScreen(),
            ),
          ],
        ),
      ],
    ),

    // ── Zone 2 : Espace Contrôleur / Staff (ShellRoute avec nav contrôleur) ───
    StatefulShellRoute.indexedStack(
      builder: (context, state, navigationShell) =>
          StaffShell(navigationShell: navigationShell),
      branches: [
        StatefulShellBranch(
          routes: [
            GoRoute(
              path: '/staff',
              builder: (context, state) => const StaffHomeScreen(),
              routes: [
                GoRoute(
                  parentNavigatorKey: _rootNavigatorKey,
                  path: 'montees',
                  builder: (context, state) => const BoardingsScreen(),
                ),
                GoRoute(
                  parentNavigatorKey: _rootNavigatorKey,
                  path: 'clients',
                  builder: (context, state) => const ClientsScreen(),
                ),
                GoRoute(
                  parentNavigatorKey: _rootNavigatorKey,
                  path: 'manifeste',
                  builder: (context, state) => const ManifestScreen(),
                ),
                GoRoute(
                  parentNavigatorKey: _rootNavigatorKey,
                  path: 'recherche-colis',
                  builder: (context, state) => const StaffParcelSearchScreen(),
                ),
                GoRoute(
                  parentNavigatorKey: _rootNavigatorKey,
                  path: 'colis',
                  builder: (context, state) => _parcelScreen(state.extra),
                ),
              ],
            ),
          ],
        ),
        StatefulShellBranch(
          routes: [
            GoRoute(
              path: '/scanner',
              builder: (context, state) => const ControllerScannerScreen(),
            ),
          ],
        ),
        StatefulShellBranch(
          routes: [
            GoRoute(
              path: '/vendre',
              builder: (context, state) => const SellTicketScreen(),
            ),
          ],
        ),
        StatefulShellBranch(
          routes: [
            GoRoute(
              path: '/vendus',
              builder: (context, state) => const SoldTodayScreen(),
              routes: [
                GoRoute(
                  parentNavigatorKey: _rootNavigatorKey,
                  path: ':reference',
                  builder: (context, state) => SoldTicketScreen(
                    reference: state.pathParameters['reference'] ?? '',
                  ),
                ),
              ],
            ),
          ],
        ),
        StatefulShellBranch(
          routes: [
            GoRoute(
              path: '/staff/profil',
              builder: (context, state) => const StaffProfileScreen(),
            ),
          ],
        ),
      ],
    ),
  ],
);

/// Écran colis : nouveau colis, ou reprise de l'encaissement d'un colis non payé (`extra` = id et montant).
ControllerParcelScreen _parcelScreen(Object? extra) {
  if (extra is Map && extra['resumeParcelId'] is int) {
    return ControllerParcelScreen(
      resumeParcelId: extra['resumeParcelId'] as int,
      resumeAmount: extra['resumeAmount'] as num?,
    );
  }
  return const ControllerParcelScreen();
}
