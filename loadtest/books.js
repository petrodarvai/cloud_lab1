import http from 'k6/http';
import { check, sleep } from 'k6';

const baseUrl = (__ENV.BASE_URL || '').replace(/\/+$/, '');
const targetVus = Number(__ENV.TARGET_VUS || 20);
const readsPerWrite = Number(__ENV.READS_PER_WRITE || 9);
const cyclePauseSeconds = Number(__ENV.CYCLE_PAUSE_SECONDS || 8);
const rampUpDuration = __ENV.RAMP_UP_DURATION || '3m';
const steadyDuration = __ENV.STEADY_DURATION || '5m';
const rampDownDuration = __ENV.RAMP_DOWN_DURATION || '2m';
const runId = (__ENV.RUN_ID || Date.now().toString(36)).replace(/[^a-zA-Z0-9]/g, '');

if (!Number.isInteger(targetVus) || targetVus < 1) {
  throw new Error('TARGET_VUS must be a positive integer');
}
if (!Number.isInteger(readsPerWrite) || readsPerWrite < 8 || readsPerWrite > 10) {
  throw new Error('READS_PER_WRITE must be an integer from 8 to 10');
}
if (!Number.isFinite(cyclePauseSeconds) || cyclePauseSeconds < 0) {
  throw new Error('CYCLE_PAUSE_SECONDS must be a non-negative number');
}
if (!runId) {
  throw new Error('RUN_ID must contain at least one alphanumeric character');
}

export const options = {
  stages: [
    { duration: rampUpDuration, target: targetVus },
    { duration: steadyDuration, target: targetVus },
    { duration: rampDownDuration, target: 0 },
  ],
  thresholds: {
    http_req_failed: ['rate<0.01'],
    checks: ['rate>0.99'],
  },
};

export default function () {
  if (!baseUrl) {
    throw new Error('Set BASE_URL to the API address');
  }

  const isbn = `lt-${runId}-${__VU}-${__ITER}`;
  const createResponse = http.post(
    `${baseUrl}/books`,
    JSON.stringify({
      title: `Load test book ${isbn}`,
      author: 'Load Test',
      isbn,
      available_copies: 1,
    }),
    { headers: { 'Content-Type': 'application/json' } },
  );

  const createSucceeded = check(createResponse, {
    'POST /books returns 201': (res) => res.status === 201,
  });
  if (!createSucceeded) {
    sleep(cyclePauseSeconds);
    return;
  }

  const bookId = createResponse.json('id');
  check(bookId, {
    'POST /books returns a book id': (id) => Number.isInteger(id) && id > 0,
  });
  if (!Number.isInteger(bookId) || bookId < 1) {
    sleep(cyclePauseSeconds);
    return;
  }

  for (let readNumber = 0; readNumber < readsPerWrite; readNumber += 1) {
    if (readNumber === 0) {
      const listResponse = http.get(`${baseUrl}/books`);
      check(listResponse, {
        'GET /books returns 200': (res) => res.status === 200,
      });
      continue;
    }

    const detailResponse = http.get(`${baseUrl}/books/${bookId}`);
    check(detailResponse, {
      'GET /books/{id} returns the newly created book': (res) => {
        if (res.status !== 200) {
          return false;
        }
        const book = res.json();
        return book.id === bookId && book.isbn === isbn;
      },
    });
  }

  sleep(cyclePauseSeconds);
}
