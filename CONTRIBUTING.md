# Contributing to Music Harmonizer 🎹

First off, thank you for considering contributing to **Music Harmonizer**! Whether you are a musician, a Python developer, or someone making their very first open-source contribution, your help is warmly welcome.

## 🔍 How Can I Contribute?

### Reporting Bugs
If you find a bug or unexpected behavior in the sequencer, scale analyzer, or MIDI exporter:
1. Check the [Issues](https://github.com) tab to see if the problem has already been reported.
2. If not, open a **New Issue** describing the steps to reproduce the bug, your operating system, and your Python version.

### Suggesting Enhancements
Have an idea for a new musical scale, chord voicing, or UI improvement? Feel free to open an issue tagged with `enhancement` to discuss it before writing code.

### Picking Up an Issue
Look for issues labeled **`good first issue`** or **`help wanted`**. Leave a quick comment on the issue saying you'd like to work on it so others know it's taken!

---

## 🛠️ Local Development Setup

1. **Fork** the repository on GitHub.
2. **Clone** your fork locally:
   ```bash
   git clone https://github.com
   cd musica-armonizzatore
   ```
3. **Install dependencies:**
   ```bash
   pip install -r musica-armonizzatore/music_harmonizer_repo/requirements.txt
   ```
4. **Run the application:**
   ```bash
   python musica-armonizzatore/music_harmonizer_repo/music_harmonizer.py
   ```

---

## 🚀 Submitting a Pull Request

1. Create a new branch from `main` for your feature or fix:
   ```bash
   git checkout -b feature/short-description
   ```
2. Keep your changes focused and clean. Follow standard Python formatting (**PEP 8**) where possible.
3. Test your changes locally to ensure the GUI and MIDI export work without errors.
4. Commit your changes with a clear message:
   ```bash
   git commit -m "feat: add support for Hirajoshi scale"
   ```
5. Push to your fork and open a **Pull Request** targeting the `main` branch of `mikiwolf/musica-armonizzatore`.
6. In the PR description, briefly explain what you changed and link the issue number (e.g., `Closes #1`).

---

## 💬 Code of Conduct & Community

Be respectful, patient, and constructive in all discussions and code reviews. We are building tools to make music programming fun and accessible for everyone!
