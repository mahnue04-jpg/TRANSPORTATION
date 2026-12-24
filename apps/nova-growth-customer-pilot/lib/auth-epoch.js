/** True only while the sign-in generation that started the request is still current. */
export function authResultIsCurrent(startedEpoch, currentEpoch) {
  return startedEpoch === currentEpoch;
}
