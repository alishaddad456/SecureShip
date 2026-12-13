// k6 run sre/k6/load-test.js
// k6 run -e BASE_URL=http://dev.secureship.local -e API_TOKEN=xxx sre/k6/load-test.js
import http from 'k6/http';
import { check, sleep } from 'k6';

const BASE = __ENV.BASE_URL || 'http://dev.secureship.local';
const TOKEN = __ENV.API_TOKEN || '';

export const options = {
  scenarios: {
    ramp: {
      executor: 'ramping-vus',
      startVUs: 0,
      stages: [
        { duration: '1m', target: 20 },   // warm-up
        { duration: '3m', target: 80 },   // load - watch the HPA scale out
        { duration: '1m', target: 150 },  // stress spike
        { duration: '1m', target: 0 },    // recovery
      ],
    },
  },
  // Thresholds mirror the SLOs in sre/SLO.md - the run FAILS if they are breached.
  thresholds: {
    http_req_failed:   ['rate<0.005'],
    http_req_duration: ['p(95)<250', 'p(99)<1000'],
    checks:            ['rate>0.99'],
  },
};

const destinations = ['Riyadh', 'Jeddah', 'Dammam', 'Dubai', 'Abu Dhabi', 'Sharjah'];

export default function () {
  // Every /api/v1 endpoint needs a token now. API_TOKEN (read+write) is used for all calls.
  const headers = { 'Content-Type': 'application/json' };
  if (TOKEN) headers.Authorization = `Bearer ${TOKEN}`;

  const create = http.post(`${BASE}/api/v1/shipments`,
    JSON.stringify({ destination: destinations[Math.floor(Math.random() * destinations.length)] }),
    { headers, tags: { name: 'create' } });
  check(create, { 'created 201': (r) => r.status === 201 });

  // All replicas share one PostgreSQL database, so reading the shipment back works even
  // when the load balancer sends this request to a different pod.
  if (create.status === 201) {
    const id = create.json('id');
    const get = http.get(`${BASE}/api/v1/shipments/${id}`, { headers, tags: { name: 'get' } });
    check(get, { 'get 200 (shared database)': (r) => r.status === 200 });
  }

  const list = http.get(`${BASE}/api/v1/shipments?limit=20`, { headers, tags: { name: 'list' } });
  check(list, { 'list 200': (r) => r.status === 200 });

  check(http.get(`${BASE}/readyz`, { tags: { name: 'ready' } }), { 'ready 200': (r) => r.status === 200 });
  sleep(0.5);
}
