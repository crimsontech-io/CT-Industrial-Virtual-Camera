# Security

## Reporting a vulnerability

Please report security problems privately through GitHub's **Security → Report a vulnerability** on this
repository, not in a public issue. Expect a first answer within a week.

## Things to know

- **GigE mode is unauthenticated**, like real GigE Vision cameras: any host that reaches UDP 3956 can discover
  the camera, take control and redirect its image stream. Use it on trusted or isolated networks only.
- The TCP front end binds to `127.0.0.1` only.
- Profiles are plain JSON in your user folder. A stream URL with a password (`rtsp://user:pass@...`) is stored
  as typed.
- `run_gige_simulator.bat` can change a network adapter binding (admin prompt, only after you confirm);
  `restore_gige_driver.bat` undoes it.
